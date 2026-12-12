"""用 Basic Pitch 多音符识别结果，与原站同歌 MIDI 逐轨按音高/起音对拍。"""
from __future__ import annotations
import json, sys, time
from pathlib import Path
from collections import defaultdict
sys.path.insert(0, '.')
from basic_pitch.inference import predict
from server.transcribe_modes import _drum_notes

orig=json.loads(Path(r'..\lingpu-re\out\original_song_result.json').read_text(encoding='utf-8'))
stem_root=Path(r'tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song')
orig_bpm=float(orig.get('bpm') or 75)

# 本地 polyphonic events: (pitch, seconds)
local={}
for source in ['piano','bass','guitar','other','vocals']:
    p=stem_root/f'{source}.wav'
    t0=time.time()
    _out,midi,_events=predict(str(p),onset_threshold=0.5,frame_threshold=0.3,minimum_note_length=80,melodia_trick=False)
    local[source]=[{"pitch":int(n.pitch),"sec":float(n.start)} for inst in midi.instruments for n in inst.notes]
    print(f"BasicPitch {source:7s}: {len(local[source])} notes in {time.time()-t0:.1f}s",flush=True)

# Drum MIDI from dedicated onset detector
local['drums']=[{"pitch":int(n['pitch']),"sec":float(n['start'])*60/orig_bpm}
                for n in _drum_notes(str(stem_root/'drums.wav'),orig_bpm)]


def match(a,b,off,tol=0.15):
    byp=defaultdict(list)
    for x in b:byp[x['pitch']].append(x['sec']+off)
    for v in byp.values():v.sort()
    used=defaultdict(set);hit=0
    for x in a:
        vals=byp.get(x['pitch'],());best=None;bd=tol+1
        for i,t in enumerate(vals):
            if i in used[x['pitch']]:continue
            d=abs(t-x['sec'])
            if d<bd:best=i;bd=d
            if t>x['sec']+tol:break
        if best is not None and bd<=tol:used[x['pitch']].add(best);hit+=1
    return hit


def score(a,b):
    best=(0,0.0)
    for k in range(-300,301,2):
        off=k*0.02;h=match(a,b,off)
        if h>best[0]:best=(h,off)
    h,off=best;pr=h/max(1,len(b));re=h/max(1,len(a));f1=2*pr*re/max(1e-9,pr+re)
    return h,off,pr,re,f1

candidates={"钢琴":["piano","other","guitar"],"贝斯":["bass","other","vocals"],"鼓":["drums"],"弦乐":["other","guitar","piano"]}
print("\n原站 MIDI vs 本地 Basic Pitch：同 pitch + 起音±150ms，允许全局平移±6s")
print(f"{'原轨':8s} {'源':8s} {'原音符':>7s} {'本地音符':>8s} {'命中':>6s} {'P':>6s} {'R':>6s} {'F1':>6s} {'offset':>7s}")
rows=[]
for track in orig.get('tracks',[]):
    name=track['instrument'];notes=json.loads(track.get('notesJson') or '[]')
    a=[{"pitch":int(n['pitch']),"sec":float(n['startTick'])*60/(orig_bpm*480)} for n in notes]
    for source in candidates.get(name,[]):
        h,off,pr,re,f1=score(a,local[source])
        print(f"{name:8s} {source:8s} {len(a):7d} {len(local[source]):8d} {h:6d} {pr:6.3f} {re:6.3f} {f1:6.3f} {off:7.2f}")
        rows.append({"original":name,"local_source":source,"orig_notes":len(a),"local_notes":len(local[source]),"matches":h,"precision":pr,"recall":re,"f1":f1,"offset":off})
out=Path(r'..\lingpu-re\out\basic_pitch_note_comparison.json')
out.write_text(json.dumps({"original_bpm":orig_bpm,"tolerance_sec":0.15,"rows":rows},ensure_ascii=False,indent=2),encoding='utf-8')
print("\nreport:",out.resolve())
