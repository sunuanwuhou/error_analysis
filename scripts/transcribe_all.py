"""批量转写 32 讲音频 → 带时间戳 JSON + TXT（faster-whisper base/int8 CPU）。

用法:
  python scripts/transcribe_all.py 15              # 只转 P15（验证质量）
  python scripts/transcribe_all.py all             # 转全部（跳过已完成的）
  python scripts/transcribe_all.py 15 16 17        # 转指定几讲
模型从本地 modelscope 缓存加载，不走网络。
输出: data/interview/transcripts/<bvid>_pNN.json / .txt
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

BVID = "BV17KCVzZEtD"
MODEL_PATH = r"C:\Users\USER\.cache\modelscope\models\pengzhendong--faster-whisper-base\snapshots\master"
AUDIO_DIR = Path("data/interview/audio")
TRANS_DIR = Path("data/interview/transcripts")
TRANS_DIR.mkdir(parents=True, exist_ok=True)
MANIFEST = AUDIO_DIR / f"{BVID}_manifest.json"

_model = None
_cc = None

# 引导模型输出简体中文，减少繁简混杂
INITIAL_PROMPT = "以下是一段简体中文的广东公务员考试面试课程录音，请用简体中文转写。"



def to_simplified(text: str) -> str:
    global _cc
    if _cc is None:
        import opencc
        _cc = opencc.OpenCC("t2s")
    s = _cc.convert(text)
    # 只纠正明确的同音错词，不做全局"体→题"（避免误伤"体现""体育"）
    s = s.replace("机场工作", "基层工作")
    return s


def get_model():
    global _model
    if _model is None:
        from faster_whisper import WhisperModel
        print(f"[model] 加载本地模型 {MODEL_PATH}", flush=True)
        _model = WhisperModel(MODEL_PATH, device="cpu", compute_type="int8")
    return _model


def fmt_ts(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def transcribe_one(page: int, title: str, duration: int) -> bool:
    json_path = TRANS_DIR / f"{BVID}_p{page:02d}.json"
    txt_path = TRANS_DIR / f"{BVID}_p{page:02d}.txt"
    if json_path.exists() and json_path.stat().st_size > 500:
        print(f"[p{page:02d}] 已转写，跳过 | {title}", flush=True)
        return True
    audio = AUDIO_DIR / f"{BVID}_p{page:02d}.m4a"
    if not audio.exists():
        print(f"[p{page:02d}] 缺音频，跳过 | {title}", flush=True)
        return False
    segments, info = get_model().transcribe(
        str(audio), language="zh", beam_size=5, vad_filter=True,
        condition_on_previous_text=False, initial_prompt=INITIAL_PROMPT,
    )
    rows, lines = [], ["# 音频转写（待校对，已繁转简）", "", f"> {title}", ""]
    n = 0
    for seg in segments:
        text = to_simplified(seg.text.strip())
        if not text:
            continue
        rows.append({"from": round(seg.start, 1), "to": round(seg.end, 1), "text": text})
        lines.append(f"[{fmt_ts(seg.start)}] {text}")
        n += 1
        if n % 50 == 0:
            print(f"[p{page:02d}] {n}段 / {fmt_ts(seg.end)}...", flush=True)
    if n < 5:
        print(f"[p{page:02d}] 仅{n}段，疑似转写失败", flush=True)
        return False
    json_path.write_text(json.dumps({
        "bvid": BVID, "page": page, "title": title, "model": "faster-whisper-base",
        "duration": round(info.duration, 1), "segments": rows,
    }, ensure_ascii=False, indent=1), encoding="utf-8")
    txt_path.write_text("\n".join(lines), encoding="utf-8")
    print(f"[p{page:02d}] 完成 {n}段 / {info.duration:.0f}s | {title}", flush=True)
    return True


def main() -> None:
    args = sys.argv[1:]
    if not args:
        print("用法: transcribe_all.py <页码|all> [页码...]")
        return
    manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    if args[0].lower() == "all":
        targets = sorted(int(k[1:]) for k in manifest if k.startswith("p"))
    else:
        targets = [int(a) for a in args]
    t0 = time.time()
    ok = 0
    for page in targets:
        v = manifest.get(f"p{page:02d}", {})
        if transcribe_one(page, v.get("title", ""), v.get("duration", 0)):
            ok += 1
    print(f"[done] {ok}/{len(targets)} 讲转写成功, 耗时{(time.time()-t0)/60:.1f}分钟", flush=True)


if __name__ == "__main__":
    main()
