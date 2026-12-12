"""同一音频的原站 MIDI vs htdemucs_6s+本地转录，逐轨音高/起始时刻对拍。
对比使用原站实际项目 JSON 与 Demucs 6s WAV 输出；输出最佳平移对齐后 pitch+onset F1。
"""
from __future__ import annotations
import json, math, sys
from pathlib import Path
from collections import defaultdict
import numpy as np

sys.path.insert(0, ".")
from server import engines
from server.transcribe_modes import _drum_notes
from server.separate6 import separate_6

orig_path = Path(r"..\lingpu-re\out\original_song_result.json")
orig = json.loads(orig_path.read_text(encoding="utf-8"))
source = Path(r"tests\_tmp\compare_song.mp3")
stems = separate_6(str(source), r"tests\_tmp\demucs_6s_real")
orig_bpm = float(orig.get("bpm") or 75)

# 原站 track name → 可对照的 Demucs stem 候选
candidates = {
    "钢琴": ["piano", "other", "guitar"],
    "贝斯": ["bass", "other", "vocals"],
    "鼓": ["drums"],
    "弦乐": ["other", "guitar", "piano"],
}

local_notes = {}
local_bpm = {}
for s,p in stems.items():
    if s == "drums":
        n = _drum_notes(p, orig_bpm)
        local_notes[s] = [{"pitch": x["pitch"], "sec": x["start"]*60/orig_bpm} for x in n]
        local_bpm[s] = orig_bpm
    else:
        res=engines.transcribe_audio(p)
        local_bpm[s]=float(res["bpm"])
        ns=[]
        for tr in res["project"].get("tracks",[]):
            for x in tr.get("notes",[]):
                ns.append({"pitch":int(x["pitch"]),"sec":float(x["start"])*60/local_bpm[s]})
        local_notes[s]=ns


def match_count(a,b,offset,tol=0.10):
    # b local times shifted by offset; greedily match same-pitch onsets
    byp=defaultdict(list)
    for x in b: byp[x["pitch"]].append(x["sec"]+offset)
    for k in byp: byp[k].sort()
    used=defaultdict(set); hit=0
    for x in a:
        arr=byp.get(x["pitch"],())
        best_i=None; best_d=tol+1
        for i,t in enumerate(arr):
            if i in used[x["pitch"]]: continue
            d=abs(t-x["sec"])
            if d<best_d: best_i=i; best_d=d
            if t>x["sec"]+tol: break
        if best_i is not None and best_d<=tol:
            used[x["pitch"]].add(best_i); hit+=1
    return hit


def best_metrics(a,b):
    best=(0,0.0)
    # Global offset range +/-5 sec, 20ms steps
    for k in range(-250,251,2):
        off=k*0.02
        h=match_count(a,b,off)
        if h>best[0]: best=(h,off)
    h,off=best
    prec=h/max(1,len(b)); rec=h/max(1,len(a)); f1=2*prec*rec/max(1e-9,prec+rec)
    return h,off,prec,rec,f1

print("原站 BPM/key:",orig_bpm,orig.get("key"))
print("本地 six-stem 输出:",list(stems))
print("容差: 同 pitch + onset ±100ms；全局时间平移搜索 ±5s\n")
print(f"{'原站轨':8s} {'原站n':>7s} {'本地源':>8s} {'本地n':>7s} {'命中':>7s} {'P':>6s} {'R':>6s} {'F1':>6s} {'offset':>8s}")
rows=[]
for tr in orig.get("tracks",[]):
    try: orig_n=json.loads(tr.get("notesJson") or "[]")
    except Exception: orig_n=[]
    orig_events=[{"pitch":int(n["pitch"]),"sec":float(n["startTick"])*60/(orig_bpm*480)} for n in orig_n if "pitch" in n and "startTick" in n]
    for s in candidates.get(tr["instrument"],[]):
        if s not in local_notes: continue
        h,off,pr,re,f1=best_metrics(orig_events,local_notes[s])
        rows.append((tr["instrument"],len(orig_events),s,len(local_notes[s]),h,pr,re,f1,off))
        print(f"{tr['instrument']:8s} {len(orig_events):7d} {s:>8s} {len(local_notes[s]):7d} {h:7d} {pr:6.3f} {re:6.3f} {f1:6.3f} {off:8.2f}")

out=Path(r"..\lingpu-re\out\note_level_stem_comparison.json")
out.write_text(json.dumps({"original_bpm":orig_bpm,"tolerance_sec":0.1,"rows":[{"original":a,"original_notes":b,"local_stem":c,"local_notes":d,"matches":e,"precision":f,"recall":g,"f1":h,"offset_sec":i} for a,b,c,d,e,f,g,h,i in rows]},ensure_ascii=False,indent=2),encoding="utf-8")
print("\n报告:",out.resolve())
