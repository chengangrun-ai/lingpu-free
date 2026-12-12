"""End-to-end: original upload contract with X-Lingpu-Project-Id, SSE stream, task snapshot."""
from __future__ import annotations
import json, sys, time
import requests

B = "http://127.0.0.1:8849"
SONG = r"tests\_tmp\compare_song.mp3"
opts = {"mode": sys.argv[1] if len(sys.argv) > 1 else "stems"}

# Create the editor project first (as the original frontend does).
r = requests.post(f"{B}/api/v1/projects", json={"name": "SSE-对比测试"}, timeout=30)
print("create project:", r.status_code)
pid = r.json()["id"]
print("projectId:", pid)

raw = open(SONG, "rb").read()
r = requests.post(f"{B}/api/v1/upload-audio/init",
                  json={"filename": "compare_song.mp3", "size": len(raw)}, timeout=30)
uid = r.json()["uploadId"]
cs = 4 * 1024 * 1024
for i in range((len(raw) + cs - 1) // cs):
    requests.post(f"{B}/api/v1/upload-audio/{uid}/chunk/{i}",
                  files={"chunk": ("b", raw[i*cs:(i+1)*cs], "application/octet-stream")},
                  timeout=180)

t0 = time.time()
r = requests.post(f"{B}/api/v1/upload-audio/{uid}/complete", json=opts,
                  headers={"X-Lingpu-Project-Id": pid}, timeout=3600)
print(f"complete: HTTP {r.status_code} in {time.time()-t0:.0f}s")
if r.status_code != 200:
    print(r.text[:600]); sys.exit(1)
j = r.json()
print("taskId:", j["taskId"], "streamUrl:", j["streamUrl"], "projectId:", j["projectId"])
assert j["projectId"] == pid, "result written to wrong project"
assert j["streamUrl"] == f"/api/v1/stream/{j['taskId']}?projectId={pid}"

# Follow the SSE stream exactly as the original frontend does.
seen, done = [], False
with requests.get(B + j["streamUrl"], stream=True, timeout=120) as s:
    print("stream HTTP", s.status_code, s.headers.get("content-type"))
    ev = None
    for line in s.iter_lines(decode_unicode=True):
        if line is None: continue
        if line.startswith("event: "): ev = line[7:]
        elif line.startswith("data: "):
            seen.append(ev)
            if ev in ("transcribe_complete", "complete", "error"):
                done = True
                break
print("events:", seen)
print("terminal received:", done)

snap = requests.get(f"{B}/api/v1/tasks/{j['taskId']}/snapshot", timeout=30)
print("snapshot:", snap.status_code)
sd = snap.json()
print("snapshot kinds:", sd.get("kinds"))
print("snapshot audioStems:", len(sd.get("audioStems") or []))
print("snapshot notesPerTrack:", [len(x) for x in sd.get("notesPerTrack") or []])

proj = requests.get(f"{B}/api/v1/projects/{pid}", timeout=60).json()
print("stored project trackCount:", proj.get("trackCount"), "tracks:", len(proj.get("tracks") or []))
for t in (proj.get("tracks") or [])[:8]:
    rich = t.get("richDataJson")
    print("  -", t.get("instrument"), "notes=", len(json.loads(t.get("notesJson") or "[]")),
          "rich=", (rich or "")[:90])
