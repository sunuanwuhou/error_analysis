"""B站课程音频转写：下载音频 → faster-whisper 转写 → 落盘带时间戳文本。
用法: python transcribe_lecture.py <bvid> <cid> <p> [model]
输出: data/interview/transcripts/<bvid>_p<p>.txt 与 .json
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

AUDIO_DIR = Path("data/interview/audio")
TRANS_DIR = Path("data/interview/transcripts")
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
TRANS_DIR.mkdir(parents=True, exist_ok=True)

UA = {"User-Agent": "Mozilla/5.0", "Referer": "https://www.bilibili.com/"}


def get_audio_url(bvid: str, cid: str) -> str:
    url = f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}&qn=16&fnval=16&fourk=0"
    req = urllib.request.Request(url, headers=UA)
    data = json.load(urllib.request.urlopen(req, timeout=30))["data"]
    audios = data["dash"]["audio"]
    # 选最低码率（够转写用，文件小）
    a = sorted(audios, key=lambda x: x.get("bandwidth", 0))[0]
    return a["baseUrl"]


def download(bvid: str, cid: str, p: str) -> Path:
    path = AUDIO_DIR / f"{bvid}_p{p}.m4a"
    if path.exists() and path.stat().st_size > 100_000:
        print(f"[audio] 复用已存在 {path.name} ({path.stat().st_size//1024//1024}MB)", flush=True)
        return path
    print("[audio] 取音频URL...", flush=True)
    audio_url = get_audio_url(bvid, cid)
    req = urllib.request.Request(audio_url, headers=UA)
    print("[audio] 下载中...", flush=True)
    with urllib.request.urlopen(req, timeout=300) as resp, open(path, "wb") as f:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    print(f"[audio] 完成 {path.stat().st_size//1024//1024}MB", flush=True)
    return path


def fmt_ts(sec: float) -> str:
    m, s = divmod(int(sec), 60)
    h, m = divmod(m, 60)
    return f"{h:02d}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


def transcribe(audio: Path, bvid: str, p: str, model_size: str):
    from faster_whisper import WhisperModel

    print(f"[asr] 加载模型 {model_size} (cpu/int8)...", flush=True)
    t0 = time.time()
    model = WhisperModel(model_size, device="cpu", compute_type="int8")
    print(f"[asr] 模型就绪 耗时{time.time()-t0:.1f}s，开始转写...", flush=True)
    t1 = time.time()
    segments, info = model.transcribe(str(audio), language="zh", beam_size=5, vad_filter=True)
    rows = []
    txt_lines = ["# 音频转写（待校对）", ""]
    n = 0
    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        rows.append({"from": round(seg.start, 1), "to": round(seg.end, 1), "text": text})
        txt_lines.append(f"[{fmt_ts(seg.start)}] {text}")
        n += 1
        if n % 20 == 0:
            print(f"[asr] 已转写 {n} 段 / {fmt_ts(seg.end)}...", flush=True)
    elapsed = time.time() - t1
    txt_path = TRANS_DIR / f"{bvid}_p{p}.txt"
    json_path = TRANS_DIR / f"{bvid}_p{p}.json"
    txt_path.write_text("\n".join(txt_lines), encoding="utf-8")
    json_path.write_text(json.dumps({"bvid": bvid, "page": p, "model": model_size,
                                     "duration": info.duration, "segments": rows},
                                    ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[done] {n}段 / 音频{info.duration:.0f}s / 转写耗时{elapsed:.0f}s "
          f"(实时率{info.duration/elapsed if elapsed else 0:.1f}x)", flush=True)
    print(f"[done] {txt_path}", flush=True)


if __name__ == "__main__":
    bvid, cid, p = sys.argv[1], sys.argv[2], sys.argv[3]
    model = sys.argv[4] if len(sys.argv) > 4 else "base"
    audio = download(bvid, cid, p)
    transcribe(audio, bvid, p, model)
