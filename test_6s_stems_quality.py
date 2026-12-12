"""对同一首歌的 htdemucs_6s 真实六轨输出做能量+转录检查，排除静音假轨。"""
from pathlib import Path
import numpy as np
import soundfile as sf
import sys, time
sys.path.insert(0, ".")
from server import engines

root = Path("tests/_tmp/demucs_6s_real/htdemucs_6s/compare_song")
order = ["vocals", "drums", "bass", "guitar", "piano", "other"]
for name in order:
    p = root / f"{name}.wav"
    if not p.is_file():
        print(name, "MISSING"); continue
    y, sr = sf.read(str(p), always_2d=False)
    if getattr(y, "ndim", 1) > 1:
        y = y.mean(axis=1)
    rms = float(np.sqrt(np.mean(y.astype("float64")**2)))
    peak = float(np.max(np.abs(y)))
    nz = float(np.mean(np.abs(y) > 1e-4))
    print(f"\n{name:7s}: sr={sr}, sec={len(y)/sr:.2f}, rms={rms:.5f}, peak={peak:.4f}, active={nz*100:.1f}%", flush=True)
    if rms > 1e-5:
        t0 = time.time()
        try:
            r = engines.transcribe_audio(str(p))
            pitches = sorted({n['pitch'] for tr in r['project']['tracks'] for n in tr['notes']})
            print(f"  pitch_track notes={r['notes']} bpm={r['bpm']} key={r.get('key')} pitches={pitches[:12]} elapsed={time.time()-t0:.1f}s", flush=True)
        except Exception as e:
            print(f"  pitch_track error={type(e).__name__}:{e}", flush=True)
    else:
        print("  SILENT", flush=True)
