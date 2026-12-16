"""批量下载 B 站课程全部分P音频（匿名，无需登录）。

用法: python scripts/fetch_all_audio.py [bvid]
输出: data/interview/audio/<bvid>_p<NN>.m4a + manifest.json
断点续传：已存在且 >100KB 的分P自动跳过；失败的记录进 manifest 可重试。
"""
from __future__ import annotations

import json
import random
import sys
import time
import urllib.request
from pathlib import Path

BVID = sys.argv[1] if len(sys.argv) > 1 else "BV17KCVzZEtD"
AUDIO_DIR = Path("data/interview/audio")
AUDIO_DIR.mkdir(parents=True, exist_ok=True)
MANIFEST = AUDIO_DIR / f"{BVID}_manifest.json"
UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0 Safari/537.36",
    "Referer": f"https://www.bilibili.com/video/{BVID}/",
}


def fetch_pages(bvid: str) -> list[dict]:
    url = f"https://api.bilibili.com/x/web-interface/view?bvid={bvid}"
    req = urllib.request.Request(url, headers=UA)
    data = json.load(urllib.request.urlopen(req, timeout=30))["data"]
    return [
        {"page": i, "cid": str(p["cid"]), "title": p["part"], "duration": p["duration"]}
        for i, p in enumerate(data["pages"], 1)
    ]


def get_audio_urls(bvid: str, cid: str) -> list[str]:
    """返回候选 URL 列表：backup 优先（主 CDN 偶发截断），base 兜底。"""
    url = f"https://api.bilibili.com/x/player/playurl?bvid={bvid}&cid={cid}&qn=16&fnval=16&fourk=0"
    req = urllib.request.Request(url, headers=UA)
    data = json.load(urllib.request.urlopen(req, timeout=30))["data"]
    audios = data["dash"]["audio"]
    if not audios:
        raise RuntimeError("无音频流（可能需要登录）")
    a = sorted(audios, key=lambda x: x.get("bandwidth", 0))[0]
    return list(a.get("backupUrl", [])) + [a["baseUrl"]]


MIN_KBPS = 32  # 正常音频约 64kbps；低于此值判定为下载不完整


def download(bvid: str, page: int, cid: str, duration: int) -> tuple[bool, int, str]:
    path = AUDIO_DIR / f"{bvid}_p{page:02d}.m4a"
    if path.exists() and path.stat().st_size > 100_000:
        kbps = path.stat().st_size * 8 / 1024 / max(duration, 1)
        if kbps >= MIN_KBPS:
            return True, path.stat().st_size, "skip"
        print(f"[p{page:02d}] 码率仅{kbps:.1f}kbps，判定不完整，重下", flush=True)
    urls = get_audio_urls(bvid, cid)  # backup 优先，规避主 CDN 截断
    last_err = "retry exhausted"
    for url in urls:
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=300) as resp:
                declared = int(resp.headers.get("Content-Length", 0))
                with open(path, "wb") as f:
                    while True:
                        chunk = resp.read(1 << 20)
                        if not chunk:
                            break
                        f.write(chunk)
            size = path.stat().st_size
            kbps = size * 8 / 1024 / max(duration, 1)
            # 双重校验：Content-Length 对齐 + 码率达标
            length_ok = not declared or size >= declared * 0.98
            if kbps >= MIN_KBPS and length_ok:
                return True, size, "ok"
            last_err = f"incomplete {kbps:.1f}kbps {size}/{declared}"
            path.unlink(missing_ok=True)
        except Exception as e:
            path.unlink(missing_ok=True)
            last_err = f"ERR {type(e).__name__}: {e}"[:120]
        time.sleep(1)
    return False, 0, last_err


def main() -> None:
    pages = fetch_pages(BVID)
    print(f"[manifest] {BVID} 共 {len(pages)} 讲, 总 {sum(p['duration'] for p in pages)//60} 分钟", flush=True)
    state = json.loads(MANIFEST.read_text(encoding="utf-8")) if MANIFEST.exists() else {}
    total_bytes = 0
    for p in pages:
        page, cid = p["page"], p["cid"]
        ok, size, note = download(BVID, page, cid, p["duration"])
        total_bytes += size
        state[f"p{page:02d}"] = {
            "cid": cid, "title": p["title"], "duration": p["duration"],
            "ok": ok, "bytes": size, "note": note, "ts": time.strftime("%Y-%m-%d %H:%M:%S"),
        }
        MANIFEST.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"[p{page:02d}] {'OK' if ok else 'FAIL'} {size//1024//1024}MB | {note} | {p['title']}", flush=True)
        time.sleep(random.uniform(0.8, 2.0))  # 温和限速，避免风控
    ok_n = sum(1 for v in state.values() if v["ok"])
    print(f"[done] 成功 {ok_n}/{len(pages)} 讲, 共 {total_bytes//1024//1024}MB", flush=True)


if __name__ == "__main__":
    main()
