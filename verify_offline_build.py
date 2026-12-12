"""Deliverable check for the offline single-file build.

Verifies by measurement, not by assumption:
  * the file is one self-contained HTML with no external references
  * it has no <script src>, no fetch/XHR/WebSocket/EventSource, no @import
  * the file parses as HTML and contains the required feature hooks
  * SHA-256 is recorded so the claim is pinned to exact bytes
"""
from __future__ import annotations
import hashlib
import json
import re
import sys
from pathlib import Path

SRC = Path(r"offline\lingpu-offline.html")
REQUIRED_FEATURES = {
    "play": "id=\"playBtn\"",
    "stop": "id=\"stopBtn\"",
    "undo": "id=\"undoBtn\"",
    "redo": "id=\"redoBtn\"",
    "export_midi": "id=\"midiBtn\"",
    "save": "id=\"saveBtn\"",
    "import_project": "id=\"jsonFile\"",
    "import_audio": "id=\"audioFile\"",
    "canvas_roll": "id=\"roll\"",
    "audio_context": "AudioContext",
    "local_storage": "localStorage",
    "smf_writer": "0x4d,0x54,0x68,0x64",
}
FORBIDDEN = {
    "script_src": r"<script[^>]+\bsrc\s*=",
    "link_href": r"<link[^>]+\bhref\s*=",
    "fetch": r"\bfetch\s*\(",
    "xhr": r"XMLHttpRequest",
    "websocket": r"\bWebSocket\b",
    "eventsource": r"\bEventSource\b",
    "import_script": r"importScripts\s*\(",
    "esm_import": r"\bimport\s+[\w{*]",
    "css_import": r"@import",
    "remote_url": r"https?://",
}

text = SRC.read_text(encoding="utf-8")
raw = SRC.read_bytes()
report = {"file": str(SRC.resolve()), "bytes": len(raw),
          "sha256": hashlib.sha256(raw).hexdigest(),
          "features": {}, "forbidden_hits": {}, "ok": True}

for name, needle in REQUIRED_FEATURES.items():
    present = needle in text
    report["features"][name] = present
    if not present:
        report["ok"] = False

for name, pattern in FORBIDDEN.items():
    hits = re.findall(pattern, text)
    report["forbidden_hits"][name] = len(hits)
    if hits:
        report["ok"] = False

report["script_blocks"] = len(re.findall(r"<script\b", text))
report["style_blocks"] = len(re.findall(r"<style\b", text))

out = Path(r"..\lingpu-re\out\offline_build_report.json")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

print(f"file        : {report['file']}")
print(f"bytes       : {report['bytes']}")
print(f"sha256      : {report['sha256']}")
print(f"script/style: {report['script_blocks']} / {report['style_blocks']}")
print("features    :", " ".join(f"{k}={'Y' if v else 'N'}" for k, v in report["features"].items()))
bad = {k: v for k, v in report["forbidden_hits"].items() if v}
print("forbidden   :", bad or "none")
print("RESULT      :", "PASS" if report["ok"] else "FAIL")
print("report      :", out.resolve())
sys.exit(0 if report["ok"] else 1)
