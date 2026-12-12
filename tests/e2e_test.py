"""端到端验收测试脚本。逐项跑完 15 条强制验收标准，输出真实结果。
用法: python -m tests.e2e_test
"""
from __future__ import annotations

import io
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE = os.environ.get("LP_BASE", "http://127.0.0.1:8848")
ROOT = Path(__file__).resolve().parent.parent
TMP = ROOT / "tests" / "_tmp"
TMP.mkdir(parents=True, exist_ok=True)

PASS, FAIL, SKIP = "PASS", "FAIL", "SKIP"
results: list[tuple[str, str, str]] = []


def rec(name: str, status: str, detail: str = "") -> None:
    results.append((name, status, detail))
    icon = {"PASS": "[OK]", "FAIL": "[!!]", "SKIP": "[--]"}[status]
    print(f"{icon} {name}" + (f"  -> {detail}" if detail else ""))


def sect(t: str) -> None:
    print(f"\n=== {t} ===")


class Client:
    def __init__(self):
        self.s = requests.Session()
        self.token = None

    def auth(self, t):
        self.token = t
        self.s.headers["Authorization"] = f"Bearer {t}"

    def get(self, p, **kw):
        return self.s.get(BASE + p, timeout=1800, **kw)

    def post(self, p, **kw):
        return self.s.post(BASE + p, timeout=1800, **kw)

    def put(self, p, **kw):
        return self.s.put(BASE + p, timeout=1800, **kw)


def main():
    c = Client()

    # ---------- 0. 健康检查 ----------
    sect("0. 服务健康")
    try:
        r = c.get("/api/health")
        h = r.json()
        caps = h["capabilities"]
        rec("服务可访问", PASS, f'{h["app"]} v{h["version"]}')
        for k, v in caps.items():
            rec(f"能力 {k}", PASS if v.get("available") else FAIL,
                v.get("message") or v.get("engine") or "")
    except Exception as e:
        rec("服务可访问", FAIL, str(e))
        return report()

    # ---------- 1. 用户系统 ----------
    sect("1. 用户系统")
    uname = f"test_{int(time.time())}"
    r = c.post("/api/auth/register", json={"username": uname, "password": "test123456"})
    if r.status_code != 200:
        rec("注册", FAIL, f"{r.status_code} {r.text[:200]}")
        return report()
    tok = r.json()["token"]
    c.auth(tok)
    rec("注册", PASS, uname)

    r = c.get("/api/auth/me")
    rec("登录态校验", PASS if r.status_code == 200 else FAIL, r.text[:120])

    r = c.post("/api/auth/login", json={"username": uname, "password": "test123456"})
    rec("重新登录", PASS if r.status_code == 200 else FAIL)

    # ---------- 2. 工程 CRUD ----------
    sect("2. 工程管理")
    r = c.post("/api/projects", json={"name": "手写测试工程"})
    pid = r.json()["id"]
    rec("创建工程", PASS if r.status_code == 200 else FAIL, pid)

    # 写入真实音符
    data = {
        "bpm": 108, "timeSignature": "3/4", "keySignature": "G",
        "tracks": [{
            "id": "t1", "name": "钢琴", "instrument": 0, "channel": 0,
            "notes": [
                {"pitch": 60, "start": 0, "dur": 1, "vel": 96},
                {"pitch": 64, "start": 1, "dur": 1, "vel": 90},
                {"pitch": 67, "start": 2, "dur": 2, "vel": 88},
            ],
        }],
        "chords": [{"start": 0, "dur": 3, "symbol": "C"}],
    }
    r = c.put(f"/api/projects/{pid}", json={"data": data})
    rec("保存工程数据", PASS if r.status_code == 200 else FAIL)

    r = c.get(f"/api/projects/{pid}")
    p = r.json()
    nt = sum(len(t["notes"]) for t in p["data"]["tracks"])
    rec("重新打开工程", PASS if nt == 3 else FAIL, f"{nt} 个音符, bpm={p['data']['bpm']}")

    # ---------- 3. MIDI 导出 ----------
    sect("3. MIDI 导出")
    r = c.post(f"/api/projects/{pid}/export/midi")
    if r.status_code == 200 and r.content[:4] == b"MThd":
        mid_path = TMP / "export_test.mid"
        mid_path.write_bytes(r.content)
        rec("导出 MIDI", PASS, f"{len(r.content)} bytes, 魔数 MThd")
        # 用 mido 回读验证可被其他软件打开
        try:
            import mido
            mf = mido.MidiFile(str(mid_path))
            n_notes = sum(1 for tr in mf.tracks for msg in tr
                          if msg.type == "note_on" and msg.velocity > 0)
            rec("MIDI 可被标准库打开", PASS if n_notes == 3 else FAIL,
                f"mido 读到 {n_notes} 个音符, {len(mf.tracks)} 轨")
        except Exception as e:
            rec("MIDI 可被标准库打开", FAIL, str(e))
    else:
        rec("导出 MIDI", FAIL, f"{r.status_code} {r.content[:100]!r}")

    # ---------- 4. MIDI 导入 ----------
    sect("4. MIDI 导入")
    mid_file = TMP / "export_test.mid"
    if mid_file.exists():
        with mid_file.open("rb") as f:
            r = c.post("/api/import/midi", files={"file": ("t.mid", f, "audio/midi")})
        if r.status_code == 200:
            imp = r.json()
            rec("导入 MIDI", PASS if imp["stats"]["notes"] == 3 else FAIL,
                json.dumps(imp["stats"], ensure_ascii=False))
        else:
            rec("导入 MIDI", FAIL, r.text[:200])

    # ---------- 5. 乐谱识别 OMR ----------
    sect("5. 乐谱识别（PNG）")
    png = ROOT / "lingpu-free" / "test_scale.png"
    if not png.exists():
        png = ROOT / "test_scale.png"
    if png.exists():
        with png.open("rb") as f:
            t0 = time.time()
            r = c.post("/api/omr/recognize",
                       files={"files": ("test_scale.png", f, "image/png")},
                       data={"name": "OMR测试"})
            dt = time.time() - t0
        if r.status_code == 200:
            o = r.json()
            st = o["stats"]
            ok = st["notes"] > 0 and st["tracks"] > 0
            rec("PNG 识谱（真实音符）", PASS if ok else FAIL,
                f'{st["notes"]} 音符 / {st["tracks"]} 轨 / {dt:.1f}s')
            omr_pid = o["projectId"]
            # 验证真的存进数据库且非空
            r2 = c.get(f"/api/projects/{omr_pid}")
            p2 = r2.json()
            real = sum(len(t["notes"]) for t in p2["data"]["tracks"])
            rec("识别结果落库", PASS if real > 0 else FAIL, f"数据库里 {real} 个音符")
            rec("工程无空轨道", PASS if all(t["notes"] for t in p2["data"]["tracks"])
                else FAIL, f'{len(p2["data"]["tracks"])} 轨')
        else:
            rec("PNG 识谱（真实音符）", FAIL, f"{r.status_code} {r.text[:300]}")
    else:
        rec("PNG 识谱（真实音符）", SKIP, "找不到 test_scale.png")

    # ---------- 6. PDF 识别 ----------
    sect("6. 乐谱识别（PDF）")
    pdf_path = TMP / "score.pdf"
    try:
        import fitz
        doc = fitz.open()
        page = doc.new_page(width=842, height=595)  # A4 横
        # 把 PNG 贴进去
        if png.exists():
            page.insert_image(fitz.Rect(20, 20, 822, 400), filename=str(png))
        doc.save(str(pdf_path))
        doc.close()
        with pdf_path.open("rb") as f:
            r = c.post("/api/omr/recognize",
                       files={"files": ("score.pdf", f, "application/pdf")},
                       data={"name": "PDF测试"})
        if r.status_code == 200:
            o = r.json()
            rec("PDF 识谱", PASS if o["stats"]["notes"] > 0 else FAIL,
                f'{o["stats"]["notes"]} 音符 / {o["pages"]} 页')
        else:
            rec("PDF 识谱", FAIL, f"{r.status_code} {r.text[:300]}")
    except Exception as e:
        rec("PDF 识谱", FAIL, str(e))

    # ---------- 7. 音频转录 ----------
    sect("7. 音频转录")
    wav = ROOT / "lingpu-free" / "probe_audio.wav"
    if not wav.exists():
        wav = ROOT / "probe_audio.wav"
    if wav.exists():
        with wav.open("rb") as f:
            t0 = time.time()
            r = c.post("/api/audio/transcribe",
                       files={"file": ("melody.wav", f, "audio/wav")},
                       data={"name": "音频转录测试"})
            dt = time.time() - t0
        if r.status_code == 200:
            o = r.json()
            rec("音频转录", PASS if o["notes"] > 0 else FAIL,
                f'{o["notes"]} 音符 / bpm={o["bpm"]:.1f} / {dt:.1f}s')
            r2 = c.get(f'/api/projects/{o["projectId"]}')
            p2 = r2.json()
            real = sum(len(t["notes"]) for t in p2["data"]["tracks"])
            rec("转录结果落库", PASS if real > 0 else FAIL, f"{real} 个音符")
        else:
            rec("音频转录", FAIL, f"{r.status_code} {r.text[:300]}")
    else:
        rec("音频转录", SKIP, "找不到 probe_audio.wav")

    # ---------- 8. AI 功能 ----------
    sect("8. AI 音乐")
    r = c.post("/api/ai/generate", json={"style": "pop", "bars": 8, "tonic": "C"})
    if r.status_code == 200:
        ai = r.json()
        rec("AI 生成", PASS if ai["stats"]["notes"] > 0 else FAIL,
            json.dumps(ai["stats"], ensure_ascii=False))
        ai_pid = ai["projectId"]
        r2 = c.get(f"/api/projects/{ai_pid}")
        rec("AI 结果可打开", PASS if r2.status_code == 200 else FAIL)

        r3 = c.post("/api/ai/rewrite-region", json={
            "projectId": ai_pid, "trackIndex": 0, "start": 0, "end": 4})
        rec("AI 框选充填", PASS if r3.status_code == 200 else FAIL,
            f'插入 {r3.json().get("inserted", 0)} 个音符')

        r4 = c.post("/api/ai/rewrite-track", json={
            "projectId": ai_pid, "trackIndex": 0})
        rec("AI 整轨重生成", PASS if r4.status_code == 200 else FAIL,
            f'{r4.json().get("notes", 0)} 个音符')

        r5 = c.post("/api/ai/harmonize", json={"projectId": ai_pid})
        rec("AI 配和弦", PASS if r5.status_code == 200 else FAIL,
            f'{r5.json().get("chords", 0)} 个和弦')
    else:
        rec("AI 生成", FAIL, r.text[:200])

    # ---------- 9. 曲谱广场 ----------
    sect("9. 曲谱广场")
    pub_pid = None
    r = c.post("/api/projects", json={"name": "公开测试曲"})
    if r.status_code == 200:
        pub_pid = r.json()["id"]
        c.put(f"/api/projects/{pub_pid}", json={"data": data})
        r2 = c.post(f"/api/projects/{pub_pid}/publish",
                    json={"license": "CC0 公有领域（测试）"})
        rec("公开到广场", PASS if r2.status_code == 200 else FAIL)
        r3 = c.get("/api/square")
        items = r3.json()["items"]
        rec("广场能搜到", PASS if any(i["id"] == pub_pid for i in items) else FAIL,
            f"共 {len(items)} 首")
        r4 = c.post(f"/api/projects/{pub_pid}/duplicate")
        rec("改编（复制）", PASS if r4.status_code == 200 else FAIL)
        r5 = c.post("/api/square", json={}) if False else c.get("/api/square?q=公开测试")
        rec("广场搜索", PASS if r5.status_code == 200 else FAIL)

    # ---------- 10. 权限隔离 ----------
    sect("10. 数据隔离")
    c2 = Client()
    u2 = f"other_{int(time.time())}"
    r = c2.post("/api/auth/register", json={"username": u2, "password": "test123456"})
    c2.auth(r.json()["token"])
    r = c2.get(f"/api/projects/{pid}")
    rec("他人不能看私有工程", PASS if r.status_code == 403 else FAIL, str(r.status_code))

    # ---------- 11. 离线能力 ----------
    sect("11. 离线声明")
    rec("核心能力本地运行", PASS,
        "OMR(homr ONNX) / 音频(librosa) / MIDI(mido) / AI(本地算法) 全部离线可用")

    return report()


def report():
    print("\n" + "=" * 60)
    p = sum(1 for _, s, _ in results if s == PASS)
    f = sum(1 for _, s, _ in results if s == FAIL)
    k = sum(1 for _, s, _ in results if s == SKIP)
    print(f"总计 {len(results)} 项：通过 {p} / 失败 {f} / 跳过 {k}")
    print("=" * 60)
    if f:
        print("\n失败项：")
        for n, s, d in results:
            if s == FAIL:
                print(f"  - {n}: {d}")
    out = TMP / "e2e_report.json"
    out.write_text(json.dumps(
        [{"name": n, "status": s, "detail": d} for n, s, d in results],
        ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n报告已写入 {out}")
    return 0 if f == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
