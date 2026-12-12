"""Compare Spotify Basic Pitch polyphonic note transcription to original site's note tracks."""
from __future__ import annotations
import json, sys, time
from pathlib import Path
from collections import defaultdict
import numpy as np
sys.path.insert(0, '.')
from basic_pitch.inference import predict

original=json.loads(Path(r'..\lingpu-re\out\original_song_result.json').read_text(encoding='utf-8'))
stem_root=Path(r'tests\_tmp\demucs_6s_real\htdemucs_6s\compare_song')
# run polyphonic transcription for each actual model stem
for source in ['piano','bass','drums','guitar','other','vocals']:
    path=stem_root/f'{source}.wav'
    t0=time.time()
    try:
        _out,midi,events=predict(str(path),onset_threshold=0.5,frame_threshold=0.3,minimum_note_length=80,melodia_trick=False)
        notes=[]
        for inst in midi.instruments:
            for n in inst.notes:
                notes.append({'pitch':n.pitch,'start':n.start,'end':n.end,'velocity':n.velocity})
        pcs=defaultdict(int)
        for n in notes: pcs[n['pitch']%12]+=1
        print(f'{source:7s}: notes={len(notes):4d}, range={min([n["pitch"] for n in notes],default=0)}..{max([n["pitch"] for n in notes],default=0)}, pc={dict(pcs)}, time={time.time()-t0:.1f}s',flush=True)
        midi.write(str(Path(r'tests\_tmp')/f'basic_pitch_{source}.mid'))
    except Exception as e:
        print(f'{source}: ERROR {type(e).__name__}: {e}',flush=True)
