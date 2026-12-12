"""同一首歌曲：原站项目轨道 vs Demucs 6-source 分轨转录的统计对拍。

说明：对比标签、音符数、音域、pitch-class 分布与起始时间，不把统计相似冒充逐波形等价。
"""
from __future__ import annotations
import json, math, sys, time
from pathlib import Path
from collections import Counter
import numpy as np

sys.path.insert(0, ".")
from server import engines

ORIG_JSON = Path(r"..\lingpu-re\out\original_song_result.json")
STEM_DIR = Path(r"tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song")
ORIG = json.loads(ORIG_JSON.read_text(encoding="utf-8"))

def note_stats(note_rows):
    pcs=Counter(); pitches=[]; times=[]
    for n in note_rows:
        p=n.get("pitch")
        if isinstance(p,(int,float)):
            pitches.append(int(p)); pcs[int(p)%12]+=1
        st=n.get("startTick", n.get("start"))
        if isinstance(st,(int,float)): times.append(float(st))
    return {"count":len(note_rows),"min_pitch":min(pitches) if pitches else None,
            "max_pitch":max(pitches) if pitches else None,"pcs":pcs,"times":times}

def cos(a,b):
    x=np.array([a.get(i,0) for i in range(12)],dtype=float)
    y=np.array([b.get(i,0) for i in range(12)],dtype=float)
    d=np.linalg.norm(x)*np.linalg.norm(y)
    return float(np.dot(x,y)/d) if d else 0.0

orig_tracks=[]
for t in ORIG.get("tracks",[]):
    rows=json.loads(t.get("notesJson") or "[]")
    orig_tracks.append({"name":t["instrument"],**note_stats(rows)})

local={}
for source in ("vocals","drums","bass","guitar","piano","other"):
    wav=STEM_DIR/f"{source}.wav"
    if not wav.exists():
        continue
    t0=time.time()
    try:
        r=engines.transcribe_audio(str(wav))
        rows=[]
        for tr in r["project"].get("tracks",[]): rows.extend(tr.get("notes",[]))
        st=note_stats(rows)
        local[source]={**st,"bpm":r["bpm"],"key":r.get("key"),"elapsed":round(time.time()-t0,1)}
    except Exception as e:
        local[source]={"error":f"{type(e).__name__}: {e}"}

print("ORIGINAL bpm/key:",ORIG.get("bpm"),ORIG.get("key"))
print("\nORIGINAL TRACKS")
for t in orig_tracks:
    print(f"  {t['name']:10s} n={t['count']:4d} range={t['min_pitch']}..{t['max_pitch']} pcs={dict(sorted(t['pcs'].items()))}")

print("\nLOCAL 6-STEM TRANSCRIPTION")
for s,v in local.items():
    if "error" in v: print(" ",s,v["error"]);continue
    print(f"  {s:7s} n={v['count']:4d} range={v['min_pitch']}..{v['max_pitch']} key={v['key']} pcs={dict(sorted(v['pcs'].items()))}")

print("\nPITCH-CLASS COSINE MATRIX (original rows × model stem columns)")
print("                 " + " ".join(f"{s:>8s}" for s in local))
for o in orig_tracks:
    vals=[cos(o["pcs"],local[s].get("pcs",{})) if "error" not in local[s] else 0 for s in local]
    best=max(range(len(vals)),key=vals.__getitem__) if vals else 0
    print(f"  {o['name']:14s} " + " ".join(f"{v:8.3f}" for v in vals) + (f"   best={list(local)[best]}" if vals else ""))

report={"original":{"bpm":ORIG.get("bpm"),"key":ORIG.get("key"),"tracks":[{k:v for k,v in t.items() if k not in ("pcs","times")} for t in orig_tracks]},
        "local":{s:{k:(dict(vv) if isinstance(vv,Counter) else vv) for k,vv in v.items() if k not in ("times",)} for s,v in local.items()},
        "pitch_class_cosine":{o['name']:{s:cos(o['pcs'],local[s].get('pcs',{})) for s in local if 'error' not in local[s]} for o in orig_tracks}}
out=Path(r"..\lingpu-re\out\stem_comparison.json")
out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")
print("\n报告:",out.resolve())
