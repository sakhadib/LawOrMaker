"""Fix known metadata gaps in the contextualised BLAD release.

Input : data/Contextualized_Bangladesh_Legal_Acts.json.gz  (original, untouched)
Output: data/BLAD_contextualized_fixed.json.gz

Fixes
1. 36 acts (1889-1911) whose government_context is
   "Historical period - context not available" are filled from a lookup of
   substantive Lieutenant-Governors of Bengal, matching the convention the
   dataset already uses for 1858-1912 (Bengal LG as head of government).
   Year -> holder rule: whoever held office for most of that year; acting
   holders are skipped (the dataset lists substantive holders only).
2. 203 repealed acts have no section text. They get has_text=False and
   language="no_text" (was "unknown"); every other act gets has_text=True.
3. The single 1799 act labelled "Company Rule (Dual System until 1772)" is
   normalised to "Company Rule" (the dual system had ended 27 years earlier).
Every changed record gets a processing_info["fix_log"] list.
"""
import gzip
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "Contextualized_Bangladesh_Legal_Acts.json.gz"
DST = ROOT / "data" / "BLAD_contextualized_fixed.json.gz"

# (name, term start, term end, years assigned in this dataset)
BENGAL_LG = [
    ("Sir Steuart Colvin Bayley", 1887, 1890, range(1888, 1891)),
    ("Sir Charles Alfred Elliott", 1890, 1895, range(1891, 1896)),
    ("Sir Alexander Mackenzie", 1895, 1898, range(1896, 1898)),
    ("Sir John Woodburn", 1898, 1902, range(1898, 1903)),
    ("Sir Andrew Henderson Leith Fraser", 1903, 1908, range(1903, 1909)),
    ("Sir Edward Norman Baker", 1908, 1911, range(1909, 1912)),
]
YEAR_TO_LG = {y: (n, s, e) for n, s, e, ys in BENGAL_LG for y in ys}


def lg_context(year):
    name, start, end = YEAR_TO_LG[year]
    return {
        "govt_system": "British Colonial Rule",
        "position_head_govt": "Lieutenant Governor of Bengal",
        "head_govt_name": name,
        "head_govt_designation": "Lieutenant Governor of Bengal Presidency",
        "how_got_power": "British Crown appointment",
        "period_years": f"{start}-{end}",
        "years_in_power": end - start,
    }


def log(act, msg):
    act.setdefault("processing_info", {}).setdefault("fix_log", []).append(msg)


def main():
    data = json.load(gzip.open(SRC, "rt", encoding="utf-8"))
    acts = data["acts"]
    n = Counter()

    for a in acts:
        g = a["government_context"]
        year = int(a["act_year"])

        if "not available" in g.get("govt_system", ""):
            if year not in YEAR_TO_LG:
                sys.exit(f"no lookup entry for {year}: {a['act_title']}")
            a["government_context"] = lg_context(year)
            log(a, "government_context filled from Bengal Lieutenant-Governor lookup")
            n["context_filled"] += 1

        if g.get("govt_system") == "Company Rule (Dual System until 1772)":
            g["govt_system"] = "Company Rule"
            log(a, "govt_system normalised from 'Company Rule (Dual System until 1772)'")
            n["label_normalised"] += 1

        has_text = bool(a["sections"])
        a["has_text"] = has_text
        if not has_text:
            a["language"] = "no_text"
            log(a, "no section text in source (repealed act); language set to no_text")
            n["no_text"] += 1

    # sanity checks
    assert n["context_filled"] == 36, n
    assert all("not available" not in a["government_context"]["govt_system"] for a in acts)
    assert all(a["has_text"] != a["csv_metadata"]["is_repealed"] for a in acts), \
        "has_text no longer equals not-repealed"

    info = data["dataset_info"]
    info["version"] = "1.1"
    info["fixes"] = dict(n)
    with gzip.open(DST, "wt", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)

    print(dict(n))
    print("govt systems:", len({a["government_context"]["govt_system"] for a in acts}))
    print("heads:", len({a["government_context"]["head_govt_name"] for a in acts}))
    print("wrote", DST.relative_to(ROOT))


if __name__ == "__main__":
    main()
