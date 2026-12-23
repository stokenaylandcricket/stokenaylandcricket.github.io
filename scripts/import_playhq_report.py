"""Load PlayHQ "Grade Statistics" report files into data/history.csv.

    python3 scripts/import_playhq_report.py report1.csv report2.csv ...

Every season and grade found in the files is replaced as a whole, so give all the files for a grade in one go
(all the Premier competitions together, for example, because they are added up as one grade). The raw reports
hold PlayHQ profile IDs, so they never go in this public repository.
"""
import csv, os, sys
from common import DATA, NUMERIC, SETTINGS, grade_label, is_junior, number, overs_to_balls, read_csv, season_name, season_year, slug, squash, tidy_name

HEAD = "Player,Season,Grade,M,Inn,NO,Runs,HS,50s,100s,Overs,Mdns,RC,Wkts,BB,5w,Ct,St".split(",")
COLUMNS = {"M": "Games Played", "Inn": "Batting Innings", "NO": "Not Outs", "Runs": "Total Runs", "50s": "50s", "100s": "100s",
           "Mdns": "Maidens", "RC": "Conceded Runs", "Wkts": "Wickets", "5w": "5 Wickets", "Ct": "Total Catches", "St": "Stumpings"}


def convert(rows, club, aliases):
    """Report rows -> one history row per player, season and grade, plus the hundreds and five-fors they prove."""
    lines, honours, profiles, juniors = {}, [], {}, 0
    for r in rows:
        if r["Club"] != club:
            continue
        if is_junior(r["Grade"], r["Competition"]):
            juniors += 1  # two juniors can share an initial and surname, so these need their own handling
            continue
        name = tidy_name(r["First Name"], r["Last Name"])
        name = aliases.get(slug(name), name)
        profiles.setdefault(name, set()).add(r["Profile ID"])
        season, grade = season_name(r["Season"]), grade_label(r["Grade"], r["Competition"])
        l = lines.setdefault((slug(name), season, grade), {"Player": name, "Season": season, "Grade": grade, **{k: 0 for k in COLUMNS},
                                                           "balls": 0, "hs": (-1, False), "bb": (0, None)})
        for k, col in COLUMNS.items():
            l[k] += number(r[col])
        l["balls"] += overs_to_balls(r["Overs"])
        innings, hs = number(r["Batting Innings"]), number(r["Highest Score"])
        # The report doesn't say if the top score was not out. It is certain only when every innings was.
        if innings:
            l["hs"] = max(l["hs"], (hs, innings == number(r["Not Outs"])))
        # PlayHQ sometimes has the wickets of a best spell without the runs. That is "4/?", never "4/0".
        wickets, conceded = number(r["Best Innings Wickets"]), number(r["Best Innings Runs"]) if r["Best Innings Runs"] != "" else None
        rank = lambda w, c: (w, -(10**6 if c is None else c))
        if wickets and rank(wickets, conceded) > rank(*l["bb"]):
            l["bb"] = (wickets, conceded)
        for kind, count, fig in (("Batting", number(r["100s"]), str(hs)), ("Bowling", number(r["5 Wickets"]), "" if conceded is None else f"{wickets}/{conceded}")):
            # Only the best one's figures are in the report; any others are listed without them.
            honours += [{"Type": kind, "Player": name, "Season": season, "Figures": fig if i == 0 else "", "Opposition": "", "Grade": grade, "Format": ""}
                        for i in range(count)]
    for l in lines.values():
        b, (hs, no), (w, c) = l.pop("balls"), l.pop("hs"), l.pop("bb")
        l["Overs"] = f"{b // 6}.{b % 6}" if b % 6 else str(b // 6)
        l["HS"], l["BB"] = "" if hs < 0 else f"{hs}{'*' if no else ''}", f"{w}/{'?' if c is None else c}" if w else ""
    shared = sorted(n for n, ids in profiles.items() if len(ids) > 1)
    if shared:
        print(f"{len(shared)} names have more than one PlayHQ profile, and their figures are added together: {', '.join(shared)}")
    return list(lines.values()), honours, juniors


def save(name, head, rows):
    with open(os.path.join(DATA, name), "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, head, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def main(paths):
    raw = []
    for p in paths:
        with open(p, encoding="utf-8-sig", newline="") as f:
            raw += list(csv.DictReader(f))
    aliases = {slug(a["PlayHQ name"]): squash(a["Name in our records"]) for a in read_csv("names.csv") if a.get("Name in our records")}
    new, honours, juniors = convert(raw, SETTINGS["playhq_club_name"], aliases)
    covered = {(l["Season"], l["Grade"]) for l in new}
    old = [r for r in read_csv("history.csv") if (season_name(r["Season"]), r["Grade"]) not in covered]
    save("history.csv", HEAD, sorted(old + new, key=lambda r: (-season_year(r["Season"]), r["Grade"], r["Player"])))
    board = read_csv("honours.csv")
    last = season_year(SETTINGS["honours_board_to_season"])  # the club's own board already covers up to here
    board = [h for h in board if season_year(h["Season"]) <= last or (season_name(h["Season"]), h["Grade"]) not in covered]
    save("honours.csv", ["Type", "Player", "Season", "Figures", "Opposition", "Grade", "Format"], board + [h for h in honours if season_year(h["Season"]) > last])
    for s, g in sorted(covered):
        ls = [l for l in new if (l["Season"], l["Grade"]) == (s, g)]
        print(f"{s} {g}: {len(ls)} players, {sum(l['Runs'] for l in ls)} runs, {sum(l['Wkts'] for l in ls)} wickets")
    if juniors:
        print(f"Left out {juniors} junior rows: they need shortened names first.")


if __name__ == "__main__":
    main(sys.argv[1:])
