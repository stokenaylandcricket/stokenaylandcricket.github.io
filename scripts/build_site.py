"""Combine the master sheet, corrections, Honours Board and PlayHQ games into site/data/stats.json."""
import json, os, re, sys, urllib.request
from collections import defaultdict
from common import (DATA, NUMERIC, ROOT, SETTINGS, STAT_FIELDS, is_junior, number, overs_to_balls, read_csv, season_name,
                    season_year, slug, squash)


def line_from_row(r, where):
    name, season, grade = squash(r.get("Player")), season_name(r.get("Season")), squash(r.get("Grade"))
    if not (name and season and grade):
        raise SystemExit(f"{where}: needs a Player, a Season like 2025/26 and a Grade.")
    if is_junior(grade) and not re.match(r"^\w\.? ", name):
        raise SystemExit(f"{where}: junior names must be shortened, like “J. Smith”, because this file is public.")
    line = {"player": name, "key": slug(name), "season": season, "grade": grade}
    line.update({field: number(r.get(col)) for col, field in NUMERIC.items()})
    hs = re.match(r"(\d+)\s*(\*)?", r.get("HS", ""))
    bb = re.match(r"(\d+)\s*[/-]\s*(\d+|\?)", r.get("BB", ""))
    line.update(highScore=int(hs[1]) if hs else 0, highScoreNotOut=bool(hs and hs[2]), ballsBowled=overs_to_balls(r.get("Overs")),
                bestWickets=int(bb[1]) if bb else 0, bestRuns=(None if bb[2] == "?" else int(bb[2])) if bb else 0)
    return line


def playhq_lines(games):
    lines, honours, results = {}, [], defaultdict(lambda: {"played": 0, "won": 0, "lost": 0, "noResult": 0})
    for gid, g in sorted(games.items(), key=lambda x: (x[1]["date"], x[0])):
        for r in g["results"]:
            t = results[(g["season"], g["grade"], r["team"])]
            t["played"] += 1
            t[{"won": "won", "lost": "lost"}.get(r["result"], "noResult")] += 1
        for p in g["players"]:
            l = lines.setdefault((p["key"], g["season"], g["grade"]),
                                 {"player": p["player"], "key": p["key"], "season": g["season"], "grade": g["grade"],
                                  **{f: 0 for f in STAT_FIELDS}, "highScoreNotOut": False})
            l["matches"] += 1
            l["catches"] += p["ct"]
            l["stumpings"] += p["st"]
            base = {"player": p["player"], "key": p["key"], "season": g["season"], "grade": g["grade"],
                    "opposition": p["opposition"], "source": "playhq"}
            for i, (runs, not_out) in enumerate(p["bat"]):
                if l["innings"] == 0 or (runs, not_out) > (l["highScore"], l["highScoreNotOut"]):
                    l["highScore"], l["highScoreNotOut"] = runs, not_out
                l["innings"] += 1
                l["notOuts"] += not_out
                l["runs"] += runs
                l["fifties"] += 50 <= runs < 100
                l["hundreds"] += runs >= 100
                if runs >= 100 and not g["junior"]:
                    honours.append({**base, "id": f"phq-{gid}-{p['key']}-bat{i}", "type": "bat", "runs": runs, "notOut": not_out})
            for i, (balls, maidens, conceded, wickets) in enumerate(p["bowl"]):
                if wickets and (wickets, -conceded) > (l["bestWickets"], -l["bestRuns"] if l["bestWickets"] else -10**6):
                    l["bestWickets"], l["bestRuns"] = wickets, conceded
                l["ballsBowled"] += balls
                l["maidens"] += maidens
                l["runsConceded"] += conceded
                l["wickets"] += wickets
                l["fiveFors"] += wickets >= 5
                if wickets >= 5 and not g["junior"]:
                    honours.append({**base, "id": f"phq-{gid}-{p['key']}-bowl{i}", "type": "bowl", "wickets": wickets, "conceded": conceded})
    rows = [{"id": "phq-" + slug(" ".join(k)), "season": k[0], "grade": k[1], "competition": k[2], "champion": False, **v}
            for k, v in results.items()]
    return lines, honours, rows


def honours_from_csv():
    out = []
    for n, r in enumerate(read_csv("honours.csv"), 2):
        e = {"id": f"board-{n}", "type": "bowl" if r["Type"].lower().startswith("bowl") else "bat", "player": r["Player"], "key": slug(r["Player"]),
             "season": season_name(r["Season"]), "opposition": r["Opposition"], "grade": r["Grade"], "format": r["Format"]}
        fig = r["Figures"]
        if e["type"] == "bat" and re.match(r"\d+\*?$", fig):
            e["runs"], e["notOut"] = int(fig.rstrip("*")), fig.endswith("*")
        elif e["type"] == "bowl" and re.match(r"\d+/\d+$", fig):
            e["wickets"], e["conceded"] = map(int, fig.split("/"))
        elif fig:
            e["note"] = fig
        out.append(e)
    return out


def results_from_csv():
    out = []
    for n, r in enumerate(read_csv("results.csv"), 2):
        e = {"id": f"result-{n}", "season": season_name(r["Season"]), "grade": r["Grade"], "competition": r["Competition"],
             "champion": r["Premiers"].lower() in ("yes", "y", "true", "1"), "finish": r["Finished"]}
        e.update({f: number(r[c]) for c, f in (("Played", "played"), ("Won", "won"), ("Lost", "lost"), ("No result", "noResult")) if r[c] != ""})
        out.append(e)
    return out


def refresh_corrections():
    url = SETTINGS.get("corrections_sheet_csv_url")
    if not url:
        return
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            text = r.read().decode("utf-8-sig")
        if not text.lstrip().startswith("Player,"):
            raise ValueError("the first heading isn’t Player")
        open(os.path.join(DATA, "corrections.csv"), "w", encoding="utf-8", newline="").write(text)
    except Exception as e:
        print(f"Couldn’t read the corrections sheet, so the last copy is used: {e}")


def build(games=None):
    if games is None:
        path = os.path.join(DATA, "playhq.json")
        games = json.load(open(path, encoding="utf-8"))["games"] if os.path.exists(path) else {}
    lines, skipped = {}, 0
    for n, r in enumerate(read_csv("history.csv"), 2):
        l = line_from_row(r, f"data/history.csv row {n}")
        if games and season_year(l["season"]) >= season_year(SETTINGS["playhq_from_season"]):
            skipped += 1  # PlayHQ covers this season, so counting the sheet too would double it
            continue
        k = (l["key"], l["season"], l["grade"])
        if k in lines:
            raise SystemExit(f"data/history.csv row {n}: {l['season']}, {l['grade']} appears twice for the same player.")
        lines[k] = l
    if skipped:
        print(f"Left out {skipped} master sheet rows for seasons PlayHQ covers, so no game counts twice.")
    phq, honours, results = playhq_lines(games)
    lines.update(phq)
    for n, r in enumerate(read_csv("corrections.csv"), 2):
        l = line_from_row(r, f"data/corrections.csv row {n}")
        lines[(l["key"], l["season"], l["grade"])] = l
    out = {"lines": list(lines.values()), "honours": honours_from_csv() + honours, "results": results_from_csv() + results,
           "lastGame": max((g["date"] for g in games.values()), default="")}
    if not lines:  # sample players show only until the first real figures arrive
        sample = json.load(open(os.path.join(DATA, "sample.json"), encoding="utf-8"))
        out["lines"], out["results"] = sample["lines"], out["results"] + sample["results"]
    return out


if __name__ == "__main__":
    refresh_corrections()
    data = build()
    os.makedirs(os.path.join(ROOT, "site", "data"), exist_ok=True)
    json.dump(data, open(os.path.join(ROOT, "site", "data", "stats.json"), "w", encoding="utf-8"), ensure_ascii=False, separators=(",", ":"))
    print(f"Built {len(data['lines'])} season lines, {len(data['honours'])} honours, {len(data['results'])} results.")
