"""Shared helpers. Standard library only, so nothing needs installing."""
import csv, json, os, re, unicodedata

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")
SETTINGS = json.load(open(os.path.join(DATA, "settings.json"), encoding="utf-8"))

JUNIOR = re.compile(r"junior|youth|rangatahi|tamariki|smash|school|college|\by(?:ea)?r?\s*\d|\bu\s?\d{1,2}\b|under\s*\d", re.I)
SENIOR = re.compile(r"premier|president|\b[1-9](?:st|nd|rd|th)\s+grade|senior|women", re.I)
NUMERIC = {"M": "matches", "Inn": "innings", "NO": "notOuts", "Runs": "runs", "50s": "fifties", "100s": "hundreds",
           "Mdns": "maidens", "RC": "runsConceded", "Wkts": "wickets", "5w": "fiveFors", "Ct": "catches", "St": "stumpings"}
STAT_FIELDS = list(NUMERIC.values()) + ["highScore", "highScoreNotOut", "ballsBowled", "bestWickets", "bestRuns"]


def season_year(text):
    m = re.search(r"\d{4}", str(text or ""))
    return int(m.group()) if m else 0


def season_name(text):
    y = season_year(text)
    return f"{y}/{(y + 1) % 100:02d}" if y else ""


def slug(text):
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def squash(text):
    return re.sub(r"\s+", " ", str(text or "")).strip()


def tidy_name(first, last):
    """PlayHQ names arrive however the player typed them: fix ALL CAPS and all lower case only."""
    def fix(part):  # a mixed-case name such as "van de Schootbrugge" or "McDonald" is left as typed
        part = squash(part)
        return part.title() if part.isupper() or part.islower() else part
    return squash(f"{fix(first)} {fix(last)}")


def short_name(name):
    parts = squash(name).split(" ")
    return parts[0][:1] + "." if len(parts) < 2 else f"{parts[0][:1]}. {parts[-1]}"


def is_junior(grade, competition=""):
    """When unsure, treat it as junior: that only shortens a name, never exposes one."""
    text = f"{competition} {grade}"
    return bool(JUNIOR.search(text)) or not SENIOR.search(text)


def grade_label(grade, competition=""):
    for pattern, label in SETTINGS.get("grade_names", {}).items():
        if re.search(pattern, grade, re.I):
            return label
    if is_junior(grade, competition):
        return "Juniors"
    for pattern, label in ((r"women", "Women"), (r"premier", "Premier"), (r"president", "Presidents")):
        if re.search(pattern, grade, re.I):
            return label
    m = re.search(r"\b([1-9](?:st|nd|rd|th))\s+grade", grade, re.I)
    return f"{m.group(1).lower()} Grade" if m else squash(re.sub(r"^NCA\s*\|\s*(The Car Company\s*-\s*)?", "", grade))


def overs_to_balls(value):
    m = re.match(r"^\s*(\d+)(?:\.(\d))?", str(value or ""))
    return int(m.group(1)) * 6 + int(m.group(2) or 0) if m else 0


def number(value):
    try:
        return int(float(str(value).replace(",", "").strip() or 0))
    except ValueError:
        return 0


def read_csv(name):
    path = os.path.join(DATA, name)
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return [{(k or "").strip(): (v or "").strip() if isinstance(v, str) else "" for k, v in r.items()}
                for r in csv.DictReader(f)]


def write_json(path, value):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, ensure_ascii=False, indent=1, sort_keys=True)
        f.write("\n")
    os.replace(tmp, path)
