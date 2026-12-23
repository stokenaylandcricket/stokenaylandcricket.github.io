"""Runs the whole sync against a made-up PlayHQ. No internet needed."""
import json, os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts"))
import build_site, sync_playhq
from common import grade_label, is_junior, short_name, tidy_name

ORG = "club"
def person(i, first, last, team, **k):
    return {"id": i, "firstName": first, "lastName": last, "roleType": "Player", "visible": True, "teamId": team, **k}
def st(**k):
    return [{"type": a, "value": b} for a, b in k.items()]
def bat(i, runs, status):
    return {"id": i, "status": status, "statistics": st(TOTAL_RUNS=runs) if runs is not None else []}

def game(gid, us, people, batting, bowling, outcome="WON", shared=()):
    return {"id": gid, "status": "FINAL", "teams": [{"id": us, "name": "SNCC " + us, "outcome": outcome}, {"id": "opp", "name": "Wakatu", "outcome": "LOST"}],
            "appearances": people + [person("x", "Other", "Side", "opp")],
            "periods": [{"name": "FIRST_INNINGS", "sharedStatistics": list(shared), "teams": [{"id": us, "discipline": "BATTING", "appearances": batting}, {"id": "opp", "discipline": "BOWLING", "appearances": []}]},
                        {"name": "SECOND_INNINGS", "teams": [{"id": "opp", "discipline": "BATTING", "appearances": [bat("x", 200, "OUT")]}, {"id": us, "discipline": "BOWLING", "appearances": bowling}]}]}

A = [person("1", "TEST", "OPENER", "t1"), person("2", "Sam", "Seamer", "t1"), person("3", "Hidden", "Person", "t1", visible=False), person("4", "Young", "Star", "t1")]
GAMES = {
    "g1": game("g1", "t1", A, [bat("1", 104, "NOT_OUT"), bat("2", 0, "OUT"), bat("3", 50, "OUT"), bat("4", None, "DID_NOT_BAT")],
               [{"id": "2", "status": None, "statistics": st(OVERS=9.4, MAIDENS=2, RUNS=31, WICKETS=5, TOTAL_CATCHES=1)}, {"id": "1", "status": None, "statistics": st(TOTAL_CATCHES=2, STUMPINGS=1)}]),
    "g2": game("g2", "t1", A, [bat("1", 20, "OUT")], [{"id": "2", "status": None, "statistics": st(OVERS=3.2, RUNS=12, WICKETS=1)}], "LOST",
               [{"type": "RETIRED_HURT", "appearances": [{"id": "1", "role": "BATTING"}]}]),
    "g3": game("g3", "t2", [person("7", "Jack", "Smith", "t2"), person("8", "Jill", "Smith", "t2")], [bat("7", 101, "OUT"), bat("8", 5, "OUT")], []),
}
class Fake:
    calls = 0
    def __init__(self): self.read = []
    def get(self, path):
        gid = path.split("/")[3]; self.read.append(gid); return {"data": GAMES[gid]}
    def get_all(self, path):
        if path.endswith("/seasons"):
            return [{"id": "s1", "name": "Summer 2026/27", "competition": {"name": "NCA | The Car Company - Senior Cricket"}},
                    {"id": "s2", "name": "Summer 2026/27", "competition": {"name": "NCA - Junior Cricket"}},
                    {"id": "s0", "name": "Summer 2025/26", "competition": {"name": "Senior Cricket"}}]
        if path.endswith("/teams"):
            assert "s0" not in path, "a season before the cut-off was fetched"
            return [{"id": "t1" if "s1" in path else "t2", "club": {"id": ORG}}, {"id": "opp", "club": {"id": "other"}}]
        gs, grade = (["g1", "g2"], "NCA | The Car Company - Premier Grade") if "t1" in path else (["g3"], "NCA | Hard Ball ( School Year 7 - 8 )")
        return [{"id": g, "status": "FINAL", "updatedAt": "u1", "grade": {"name": grade}, "schedule": {"date": "2026-11-0" + g[1]}} for g in gs] + [{"id": "later", "status": "UPCOMING"}]

printed = []
fake = Fake()
data = sync_playhq.sync(fake, ORG, "secret", ["Young Star"], None, printed.append)
again = Fake()
assert sync_playhq.sync(again, ORG, "secret", ["Young Star"], data, printed.append) == data and again.read == [], "unchanged games were read again"
text = json.dumps(data) + "\n".join(printed)
for private in ("Jack", "Jill", "Young", "Hidden"):
    assert private not in text, private + " leaked"
lines, honours, results = build_site.playhq_lines(data["games"])
by = {(l["player"], l["grade"], k[0]): l for k, l in lines.items()}
o = by[("Test Opener", "Premier", "test-opener")]
assert (o["matches"], o["innings"], o["notOuts"], o["runs"], o["highScore"], o["highScoreNotOut"], o["hundreds"], o["catches"], o["stumpings"]) == (2, 2, 2, 124, 104, True, 1, 2, 1), o
s = by[("Sam Seamer", "Premier", "sam-seamer")]
assert (s["ballsBowled"], s["runsConceded"], s["wickets"], s["bestWickets"], s["bestRuns"], s["fiveFors"], s["maidens"], s["notOuts"]) == (78, 43, 6, 5, 31, 1, 2, 0), s
assert len([l for l in lines.values() if l["player"] == "J. Smith" and l["grade"] == "Juniors"]) == 2, "two J. Smiths were merged"
assert sorted((h["type"], h["player"]) for h in honours) == [("bat", "Test Opener"), ("bowl", "Sam Seamer")]
assert {(r["competition"], r["played"], r["won"], r["lost"]) for r in results} == {("SNCC t1", 2, 1, 1), ("SNCC t2", 1, 1, 0)}
class Empty(Fake):
    def get_all(self, path): return []
try:
    sync_playhq.sync(Empty(), ORG, "secret", [], data, printed.append); raise SystemExit("an empty answer wiped the data")
except RuntimeError: pass
for g, want in {"NCA | The Car Company - 2nd Grade Competition": "2nd Grade", "Premier Men": "Premier", "Presidents Grade": "Presidents", "3RD GRADE": "3rd Grade",
                "NCA | Dual Pitch Smash ( School Year 3 - 4 )": "Juniors", "Something new": "Juniors"}.items():
    assert grade_label(g) == want, (g, grade_label(g))
assert is_junior("Girls U15", "Senior Cricket") and not is_junior("Challenge Cup", "NCA Senior Cricket")
assert short_name("Mary Jane Smith") == "M. Smith" and tidy_name("Ross", "McDONALD") == "Ross McDONALD" and tidy_name(" JO ", "o'brien") == "Jo O'Brien" and tidy_name("John", "van de Schootbrugge") == "John van de Schootbrugge"
import import_playhq_report as rep
def row(first, grade, **k):
    base = {c: "" for c in list(rep.COLUMNS.values()) + ["Overs", "Highest Score", "Best Innings Wickets", "Best Innings Runs"]}
    return {**base, "First Name": first, "Last Name": "Bat", "Profile ID": first, "Club": "SNCC", "Season": "Summer 2025/26", "Grade": grade, "Competition": "Senior Cricket", **k}
got, hon, _ = rep.convert([row("A", "NCA Premier Competition", **{"Games Played": "2", "Batting Innings": "2", "Total Runs": "130", "Highest Score": "100", "100s": "1", "Overs": "3.4"}),
                           row("A", "Tasman Premier League", **{"Games Played": "1", "Batting Innings": "1", "Not Outs": "1", "Total Runs": "100", "Highest Score": "100", "100s": "1", "Overs": "2.3", "Wickets": "5", "Best Innings Wickets": "5", "Best Innings Runs": "9", "5 Wickets": "1"}),
                           row("B", "Presidents Grade City", Club="Other")], "SNCC", {})
assert len(got) == 1 and (got[0]["Grade"], got[0]["M"], got[0]["Runs"], got[0]["HS"], got[0]["Overs"], got[0]["BB"]) == ("Premier", 3, 230, "100*", "6.1", "5/9"), got
assert len(hon) == 3
got, _, _ = rep.convert([row("C", "Premier", **{"Games Played": "1", "Wickets": "4", "Best Innings Wickets": "4"}), row("C", "Premier League", **{"Games Played": "1", "Wickets": "3", "Best Innings Wickets": "3", "Best Innings Runs": "9"})], "SNCC", {})
assert got[0]["BB"] == "4/?", got
build_site.build()  # the real data files must be readable
print("All checks passed.")
