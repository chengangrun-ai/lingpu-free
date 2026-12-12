"""Compare the exact track names shown by the original site against ours.

Naming conformance was checked against the vocabulary table. This checks the
stronger claim: the literal strings the original editor renders for the same kind
of project, compared with the strings our project renders.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path

import requests

OUT = Path(r"C:\Cami chan\dsh工作塔台\lingpu-re\out")

# Captured earlier from the live original site (transcribe option panel + a
# six-stem project created there).
SITE_SIX_STEM_PANEL = "拆成 6 条音频：人声、鼓、贝斯、吉他、钢琴、其他。"
SITE_SIX_STEM_TRACKS = ["人声·分轨", "鼓·分轨", "贝斯·分轨",
                        "吉他·分轨", "钢琴·分轨", "其他·分轨"]
SITE_FULL_TRACKS_SAMPLE = ["钢琴", "贝斯", "鼓", "弦乐"]

LOCAL = requests.get(
    "http://127.0.0.1:8849/api/v1/projects/2f6bcbdfed174a97ae7e6a95fd8a0815",
    timeout=120).json()
local_names = [t["instrument"] for t in (LOCAL.get("tracks") or [])]

site_stems = set(SITE_SIX_STEM_TRACKS)
local_stems = [n for n in local_names if n.endswith("·分轨")]

print("original site, six-stem project track names:")
print(f"  {SITE_SIX_STEM_TRACKS}")
print("original site, panel text:")
print(f"  {SITE_SIX_STEM_PANEL}")
print()
print("our project track names:")
print(f"  {local_names}")
print()

stems_match = set(local_stems) == site_stems
print(f"stem track names identical: {stems_match}")
if not stems_match:
    print(f"  only on site:  {sorted(site_stems - set(local_stems))}")
    print(f"  only on ours:  {sorted(set(local_stems) - site_stems)}")

# The panel lists names without the ·分轨 suffix, in a fixed order.
panel_names = ["人声", "鼓", "贝斯", "吉他", "钢琴", "其他"]
order_ok = local_stems == [n + "·分轨" for n in panel_names]
print(f"stem order matches the panel order: {order_ok}")
print(f"  panel order : {[n+'·分轨' for n in panel_names]}")
print(f"  our order   : {local_stems}")

# Pitched track names we emit, compared to the naming convention (no suffix).
pitched = [n for n in local_names if not n.endswith("·分轨")]
print()
print(f"our pitched track names: {pitched}")
allowed = {"钢琴", "贝斯", "鼓", "吉他", "其他", "弦乐", "人声"}
unknown = [n for n in pitched if n not in allowed]
print(f"names outside the site vocabulary: {unknown if unknown else 'none'}")

report = {
    "site_panel_text": SITE_SIX_STEM_PANEL,
    "site_stem_tracks": SITE_SIX_STEM_TRACKS,
    "local_track_names": local_names,
    "local_stem_tracks": local_stems,
    "stem_names_identical": stems_match,
    "stem_order_matches_panel": order_ok,
    "pitched_names_outside_vocabulary": unknown,
}
(OUT / "naming_literal_compare.json").write_text(
    json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print("\nreport:", OUT / "naming_literal_compare.json")