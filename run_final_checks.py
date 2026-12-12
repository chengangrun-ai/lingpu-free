"""Run every check that supports a claim, in one place, and report honestly.

Each item below either has a measurement behind it or is marked as not done.
Nothing is asserted from memory.
"""
from __future__ import annotations
import hashlib
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path

import mido
import requests

ROOT = Path(r"C:\Cami chan\dsh工作塔台")
FREE = ROOT / "lingpu-free"
OUT = ROOT / "lingpu-re" / "out"
B = "http://127.0.0.1:8849"
PID = "2f6bcbdfed174a97ae7e6a95fd8a0815"

results = []


def check(name, ok, detail):
    results.append({"check": name, "ok": bool(ok), "detail": detail})
    print(f"[{'PASS' if ok else 'FAIL'}] {name}: {detail}")


# 1. modules import
sys.path.insert(0, str(FREE))
mods = ["server.separate6", "server.transcribe_modes", "server.compat",
        "server.music", "server.instruments", "server.bridge"]
bad = []
for m in mods:
    try:
        __import__(m)
    except Exception as e:
        bad.append(f"{m}: {e}")
check("server modules import", not bad, f"{len(mods)} modules" if not bad else "; ".join(bad))

# 2. offline single file
off = json.loads((OUT / "offline_build_report.json").read_text(encoding="utf-8"))
check("offline file self-contained", off["ok"],
      f"{off['bytes']} bytes, sha256 {off['sha256'][:16]}..., "
      f"forbidden hits none={not any(off['forbidden_hits'].values())}")

# 3. recovered sources hash integrity
rp = OUT / "recovered_sources"
man = json.loads((rp / "manifest.json").read_text(encoding="utf-8"))
mism = [c["file"] for c in man["chunks"]
        if hashlib.sha256((rp / "chunks" / c["file"]).read_bytes()).hexdigest()
        != c["recovered_sha256"]]
check("recovered source hashes", not mism,
      f"{len(man['chunks'])} files, {len(mism)} mismatches")

# 4. project structure + six real stems
p = requests.get(f"{B}/api/v1/projects/{PID}", timeout=120).json()
tracks = p.get("tracks") or []
pitched = [t for t in tracks if not t.get("richDataJson")]
audio = [t for t in tracks if t.get("richDataJson")]
notes = {t["instrument"]: len(json.loads(t.get("notesJson") or "[]")) for t in pitched}
check("project has 6 audio stems", len(audio) == 6,
      f"audio tracks={len(audio)}, pitched tracks={len(pitched)}")
check("project has transcribed notes", sum(notes.values()) > 0,
      f"{sum(notes.values())} notes: {notes}")

# 5. each stem URL actually serves audio
ok_urls, sizes = 0, []
for t in audio:
    meta = json.loads(t["richDataJson"])
    url = meta.get("url", "")
    r = requests.get(B + url, timeout=180, stream=True)
    if r.status_code == 200 and "audio" in (r.headers.get("content-type") or ""):
        ok_urls += 1
    sizes.append((meta.get("sourceStem"), r.status_code))
    r.close()
check("all stem URLs serve audio", ok_urls == len(audio),
      f"{ok_urls}/{len(audio)} ok, {sizes}")

# 6. MIDI export
r = requests.post(f"{B}/api/v1/projects/{PID}/export-midi", json={}, timeout=180)
midi_ok = r.status_code == 200 and r.content[:4] == b"MThd"
ntr = nnote = 0
if midi_ok:
    mf = mido.MidiFile(file=io.BytesIO(r.content))
    ntr = len(mf.tracks)
    nnote = sum(1 for tr in mf.tracks for g in tr if g.type == "note_on" and g.note)
check("MIDI export valid", midi_ok,
      f"HTTP {r.status_code}, {len(r.content)} bytes, {ntr} tracks, {nnote} notes")

# 7. bundle export contains midi + stems
r = requests.post(f"{B}/api/v1/projects/{PID}/export-bundle", json={}, timeout=900)
ok_zip = r.status_code == 200
names = []
if ok_zip:
    zf = zipfile.ZipFile(io.BytesIO(r.content))
    names = zf.namelist()
check("bundle export", ok_zip and any(n.endswith(".mid") for n in names)
      and sum(1 for n in names if n.endswith(".wav")) == 6,
      f"{len(r.content)/1e6:.1f}MB, files={len(names)}, "
      f"wav={sum(1 for n in names if n.endswith('.wav'))}")

# 8. key structure matches frontend schema
from server.compat import _key_to_api
k = _key_to_api("G#")
schema_ok = (isinstance(k.get("tonic"), str) and k.get("mode") in ("major", "minor")
             and isinstance(k.get("fifths"), int) and isinstance(k.get("source"), str)
             and k["tonic"] == "Ab" and k["fifths"] == -4)
check("key schema", schema_ok, f"G# -> {k}")

# 9. drum MIDI uses channel 9
from server import music as mm
d = mm.new_project_data(bpm=75)
t = mm.new_track("鼓", 128, 9)
t["notes"] = [mm.new_note(36, 0, 0.25, 100)]
d["tracks"] = [t]
mf = mido.MidiFile(file=io.BytesIO(mm.project_to_midi(d)))
ch9 = any(g.channel == 9 for tr in mf.tracks for g in tr
          if g.type == "note_on" and g.note)
check("drum track on MIDI channel 9", ch9, "note_on channel checked")

# summary
passed = sum(1 for r in results if r["ok"])
print()
print(f"=== {passed}/{len(results)} checks passed ===")

(OUT / "FINAL_CHECKS.json").write_text(
    json.dumps({"passed": passed, "total": len(results), "checks": results},
               ensure_ascii=False, indent=2), encoding="utf-8")
sys.exit(0 if passed == len(results) else 1)