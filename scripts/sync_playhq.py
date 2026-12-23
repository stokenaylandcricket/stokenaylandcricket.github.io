"""Fetch finished games from PlayHQ and store the club's figures in data/playhq.json.

Needs two environment variables, kept as GitHub secrets: PLAYHQ_API_KEY and PLAYHQ_ORG_ID.
Optional secret PRIVATE_NAMES: full names, separated by commas, to always shorten (e.g. under-18s in senior sides).

Anything this prints can be read by the public, so it never prints a junior's name.
On any error the previous data is left untouched.
"""
import csv, hashlib, hmac, json, os, sys, time, urllib.error, urllib.request
from collections import Counter
from common import (DATA, ROOT, SETTINGS, grade_label, is_junior, overs_to_balls, read_csv, season_name, season_year,
                    short_name, slug, squash, tidy_name, write_json)

HOST = "https://api.playhq.com"
VERSION = 1  # raise this when the reading of a scorecard changes, so every game is read again
OUT = os.path.join(DATA, "playhq.json")


class Client:
    def __init__(self, key, tenant):
        self.headers = {"x-api-key": key, "x-phq-tenant": tenant, "accept": "application/json", "user-agent": "sncc-stats"}
        self.calls = 0

    def get(self, path):
        for attempt in range(4):
            self.calls += 1
            try:
                with urllib.request.urlopen(urllib.request.Request(HOST + path, headers=self.headers), timeout=40) as r:
                    return json.load(r)
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 3:
                    time.sleep(3 * 2 ** attempt)
                    continue
                hint = {401: "the API key was refused", 403: "the API key or tenant was refused",
                        404: "not found: check the organisation ID and tenant"}.get(e.code, "")
                raise RuntimeError(f"PlayHQ answered {e.code} for {path.split('?')[0]} {hint}".strip()) from None
            except (urllib.error.URLError, TimeoutError) as e:
                if attempt == 3:
                    raise RuntimeError(f"PlayHQ could not be reached: {e}") from None
                time.sleep(3 * 2 ** attempt)

    def get_all(self, path):
        out, cursor = [], None
        while True:
            page = self.get(path + (f"?cursor={cursor}" if cursor else ""))
            out += page.get("data") or []
            meta = page.get("metadata") or {}
            cursor = meta.get("nextCursor") if meta.get("hasMore") else None
            if not cursor:
                return out


def stats_of(row):
    return {s.get("type"): s.get("value") or 0 for s in row.get("statistics") or []}


def result_of(outcome):
    o = outcome or ""
    return "won" if o.startswith("WON") else "lost" if o.startswith("LOST") else "other"


class Namer:
    """Turns PlayHQ people into the name and key that are safe to store publicly."""
    def __init__(self, secret, private_names, aliases):
        self.secret = secret.encode()
        self.private = {slug(n) for n in private_names if n.strip()}
        self.aliases = {slug(a["PlayHQ name"]): squash(a["Name in our records"]) for a in aliases
                        if a.get("PlayHQ name") and a.get("Name in our records")}

    def __call__(self, person, junior):
        full = tidy_name(person.get("firstName"), person.get("lastName"))
        if junior or slug(full) in self.private:
            # A keyed fingerprint keeps two "J. Smith"s apart without revealing either full name.
            tag = hmac.new(self.secret, slug(full).encode(), hashlib.sha256).hexdigest()[:10]
            return short_name(full), "p-" + tag
        name = self.aliases.get(slug(full), full)
        return name, slug(name)


def read_game(game, club_team_ids, grade, junior, season, namer, warn):
    """One scorecard -> one row per club player, plus a result for each club team."""
    teams = {t["id"]: t for t in game.get("teams") or []}
    people = {a["id"]: a for a in game.get("appearances") or []
              if a.get("roleType") == "Player" and a.get("visible") is True and a.get("teamId") in club_team_ids}
    periods = [p for p in game.get("periods") or [] if "SUPER" not in (p.get("name") or "").upper()]
    played = any(a.get("statistics") for p in periods for t in p.get("teams") or [] for a in t.get("appearances") or [])
    rows = {}
    if played:
        for pid, a in people.items():
            name, key = namer(a, junior)
            opponent = next((t["name"] for i, t in teams.items() if i != a["teamId"]), "")
            rows[pid] = {"player": name, "key": key, "opposition": opponent, "bat": [], "bowl": [], "ct": 0, "st": 0}
        for p in periods:
            hurt = {a["id"] for e in p.get("sharedStatistics") or [] if e.get("type") == "RETIRED_HURT"
                    for a in e.get("appearances") or [] if a.get("role") == "BATTING"}
            dismissed = {a["id"] for e in p.get("sharedStatistics") or [] for a in e.get("appearances") or []
                         if a.get("role") == "BATTING"}
            for t in p.get("teams") or []:
                for a in t.get("appearances") or []:
                    row = rows.get(a["id"])
                    if row is None:
                        continue
                    s, status = stats_of(a), a.get("status")
                    if t.get("discipline") == "BATTING":
                        if status == "DID_NOT_BAT" or (status is None and not s):
                            continue
                        if status not in ("OUT", "NOT_OUT"):
                            warn(f"batting status {status}")
                        out = (status == "OUT" or (status != "NOT_OUT" and a["id"] in dismissed)) and a["id"] not in hurt
                        row["bat"].append([int(s.get("TOTAL_RUNS", 0)), not out])
                    elif t.get("discipline") == "BOWLING":
                        balls = overs_to_balls(s.get("OVERS", 0))
                        if balls:
                            row["bowl"].append([balls, int(s.get("MAIDENS", 0)), int(s.get("RUNS", 0)), int(s.get("WICKETS", 0))])
                        row["ct"] += int(s.get("TOTAL_CATCHES", s.get("CATCHES_AS_FIELDER", 0) + s.get("CATCHES_AS_WICKET_KEEPER", 0)))
                        row["st"] += int(s.get("STUMPINGS", 0))
    results = [{"team": t["name"], "result": result_of(t.get("outcome"))} for i, t in teams.items() if i in club_team_ids]
    return {"season": season, "grade": grade, "junior": junior, "players": list(rows.values()), "results": results}


def sync(client, org_id, secret, private_names=(), previous=None, log=print):
    first = season_year(SETTINGS["playhq_from_season"])
    namer = Namer(secret, private_names, read_csv("names.csv"))
    settings_mark = json.dumps([VERSION, sorted(namer.private), sorted(namer.aliases.items()), SETTINGS.get("grade_names")])
    mark = hmac.new(secret.encode(), settings_mark.encode(), hashlib.sha256).hexdigest()[:16]
    old = (previous or {}).get("games", {}) if (previous or {}).get("mark") == mark else {}
    warnings, seen_grades, games, read = Counter(), {}, {}, 0

    seasons = [s for s in client.get_all(f"/v1/organisations/{org_id}/seasons") if season_year(s.get("name")) >= first]
    log(f"Seasons from {SETTINGS['playhq_from_season']}: {len(seasons)}")
    for s in seasons:
        competition = (s.get("competition") or {}).get("name") or ""
        teams = [t for t in client.get_all(f"/v1/seasons/{s['id']}/teams") if (t.get("club") or {}).get("id") == org_id]
        ids = {t["id"] for t in teams}
        log(f"  {competition}, {s.get('name')}: {len(teams)} club teams")
        for t in teams:
            for g in client.get_all(f"/v1/teams/{t['id']}/fixture"):
                if g["id"] in games or g.get("status") not in ("FINAL", "ABANDONED"):
                    continue
                stamp = g.get("updatedAt") or ""
                if stamp and old.get(g["id"], {}).get("stamp") == stamp:
                    games[g["id"]] = old[g["id"]]
                    continue
                raw_grade = (g.get("grade") or t.get("grade") or {}).get("name") or ""
                junior, label = is_junior(raw_grade, competition), grade_label(raw_grade, competition)
                junior = junior or label == "Juniors"
                seen_grades[raw_grade] = label + (" (names shortened)" if junior else "")
                summary = client.get(f"/v2/games/{g['id']}/summary")["data"]
                read += 1
                games[g["id"]] = {"stamp": stamp, "date": (g.get("schedule") or {}).get("date") or "",
                                  **read_game(summary, ids, label, junior, season_name(s.get("name")), namer,
                                              lambda w: warnings.update([w]))}
    if (previous or {}).get("games") and not games:
        raise RuntimeError("PlayHQ returned no finished games although we already hold some. Keeping the old data.")
    for raw, label in sorted(seen_grades.items()):
        log(f"  Grade “{raw}” is shown as {label}")
    for w, n in warnings.items():
        log(f"  Not recognised, please check: {w} ({n} times)")
    log(f"Finished games: {len(games)}. Scorecards read this time: {read}. Requests: {client.calls}.")
    return {"mark": mark, "games": games}


def write_name_check(games):
    """Adult names from PlayHQ that match nobody in the club's older records: likely spelling differences."""
    known = {slug(r["Player"]) for r in read_csv("history.csv") + read_csv("honours.csv") if r.get("Player")}
    new = sorted({p["player"] for g in games.values() if not g["junior"] for p in g["players"]
                  if not p["key"].startswith("p-") and p["key"] not in known})
    with open(os.path.join(DATA, "names-to-check.csv"), "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["PlayHQ name with no match in our older records"])
        w.writerows([n] for n in new)


def main():
    key, org = os.environ.get("PLAYHQ_API_KEY", "").strip(), os.environ.get("PLAYHQ_ORG_ID", "").strip()
    if not key or not org:
        print("No PlayHQ key or organisation ID yet, so nothing was fetched.")
        return 0
    lines = []
    def log(text):
        lines.append(text)
        print(text)
    previous = json.load(open(OUT, encoding="utf-8")) if os.path.exists(OUT) else None
    code = 0
    try:
        data = sync(Client(key, SETTINGS["playhq_tenant"]), org, key, os.environ.get("PRIVATE_NAMES", "").split(","), previous, log)
        if data != previous:
            write_json(OUT, data)
            write_name_check(data["games"])
            log("New figures saved.")
        else:
            log("Nothing has changed since last time.")
    except Exception as e:  # keep the last good data, and make the failure visible
        log(f"SYNC FAILED: {e if isinstance(e, RuntimeError) else 'unexpected data, ' + type(e).__name__ + ' ' + str(e)[:80]}")
        code = 1
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write("### PlayHQ sync\n```\n" + "\n".join(lines) + "\n```\n")
    return code


if __name__ == "__main__":
    sys.exit(main())
