"""Verify our instrument naming matches the original site exactly.

The task asks for "the same instrument classification/naming as the original site".
Naming is something that can be matched exactly, unlike model accuracy. This
compares our output names against the vocabulary recovered from the site's own
frontend bundle.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Cami chan\dsh工作塔台\lingpu-free")
from server import instruments as inst

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")

# Vocabulary taken from the site's own bundle (score-layout worker bases table).
SITE_BASES = {
    "钢琴": ["钢琴", "三角钢琴", "风琴", "管风琴"],
    "吉他": ["吉他", "木吉他", "古典吉他", "尼龙吉他", "电吉他",
             "电吉他清音", "电吉他失真"],
    "贝斯": ["贝斯", "电贝斯", "低音贝斯"],
    "鼓": ["鼓", "架子鼓", "打击乐"],
    "弦乐": ["弦乐", "弦乐合奏", "小提琴", "中提琴", "大提琴", "竖琴"],
    "人声": ["人声", "人声原声", "人声合唱"],
    "木管": ["木管", "长笛", "单簧管", "双簧管", "萨克斯", "笛子"],
    "铜管": ["铜管", "小号", "长号", "圆号"],
    "合成器": ["合成器"],
    "民乐": ["古筝", "二胡", "琵琶"],
}
SITE_PROGRAMS = {"人声": 80, "主唱": 80, "合唱": 80, "和声": 80, "钢琴": 0,
                 "贝斯": 33, "鼓": 128, "吉他": 24, "古典吉他": 24,
                 "木吉他": 25, "电吉他清音": 27, "电吉他失真": 30,
                 "弦乐": 48, "主旋律": 80}

rows = []
missing = []
for group, names in SITE_BASES.items():
    for n in names:
        if n not in inst.BASE_TO_GROUP:
            missing.append(n)
        got = inst.group_of(n)
        ok = (got == group) or (got in SITE_BASES and group in SITE_BASES.get(got, []))
        rows.append({"name": n, "site_group": group,
                     "our_group": got, "match": got == group})

# Program numbers
prog_bad = []
for n, p in SITE_PROGRAMS.items():
    ours = inst.midi_program(n)
    if ours != p:
        prog_bad.append({"name": n, "site": p, "ours": ours})

print(f"site vocabulary entries: {len(rows)}")
print(f"names missing from our table: {missing if missing else 'none'}")
uncategorized = [r for r in rows if r["our_group"] != r["site_group"]]
print(f"group mismatches: {len(uncategorized)}")
for r in uncategorized:
    print(f"  {r['name']}: site={r['site_group']} ours={r['our_group']}")
print(f"program mismatches: {prog_bad if prog_bad else 'none'}")

# Check the six stem names we emit match the site's six stem names.
SITE_STEMS = ["人声", "鼓", "贝斯", "吉他", "钢琴", "其他"]
from server.transcribe_modes import SOURCE_ORDER, INSTRUMENT_CN
ours_stems = [inst.SOURCE_TO_CN[s] for s in SOURCE_ORDER] if hasattr(inst, "SOURCE_TO_CN") else []
if not ours_stems:
    from server import separate6
    ours_stems = [separate6.SOURCE_TO_CN[s] for s in separate6.ORIGINAL_ORDER]
stems_match = sorted(ours_stems) == sorted(SITE_STEMS)
print(f"\nsix stem names: site={SITE_STEMS}")
print(f"                ours={ours_stems}")
print(f"                match={stems_match}")

# Track names actually stored in a real project
import requests
p = requests.get("http://127.0.0.1:8849/api/v1/projects/2f6bcbdfed174a97ae7e6a95fd8a0815",
                 timeout=120).json()
stored = [t["instrument"] for t in (p.get("tracks") or [])]
print(f"\ntrack names in a real project: {stored}")

out = {
    "site_vocabulary": len(rows),
    "missing_names": missing,
    "group_mismatches": uncategorized,
    "program_mismatches": prog_bad,
    "stem_names_match": stems_match,
    "stored_track_names": stored,
}
(OUT / "naming_conformance.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", (OUT / "naming_conformance.json"))