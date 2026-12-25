#!/usr/bin/env python3
"""
ark_audio.py - 火山方舟 Doubao-Seed-Audio-1.5 (261128) 一键拟音/音效/音频生成脚本
自动通过 secrets_loader.py 读取环境变量 ARK_API_KEY 或本地 secrets.json。

用法示例：
  python ark_audio.py --prompt "2秒纯ASMR物理拟音：清脆咬威化脆筒咔滋声，无BGM无人声" --out "<WORKSPACE_DIR>/音频文件/独立杯零食ASMR/volc_crunch.wav"
"""
import argparse
import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

from secrets_loader import get_secret

API_URL = "https://ark.cn-beijing.volces.com/api/v3/contents/generations"
DEFAULT_MODEL = "doubao-seed-audio-1-5-261128"


def generate_audio(prompt: str, out_path: Path, model: str = DEFAULT_MODEL, timeout: int = 180) -> dict:
    api_key = get_secret("ARK_API_KEY")
    payload = {
        "model": model,
        "content": [{"type": "text", "text": prompt}],
    }
    req = urllib.request.Request(
        API_URL,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        res = json.loads(resp.read().decode("utf-8"))

    audios = res.get("content", {}).get("audios", [])
    if not audios or not audios[0].get("url"):
        raise RuntimeError(f"Unexpected Ark response: {res}")

    audio_url = audios[0]["url"]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(audio_url, timeout=120) as r:
        out_path.write_bytes(r.read())
    return res


def main():
    ap = argparse.ArgumentParser(description="Generate audio/SFX via Volcengine Ark Doubao-Seed-Audio-1.5")
    ap.add_argument("--prompt", required=True, help="Audio/SFX generation prompt")
    ap.add_argument("--out", required=True, help="Output .wav file path")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Ark model ID (default: {DEFAULT_MODEL})")
    args = ap.parse_args()

    out = Path(args.out)
    res = generate_audio(args.prompt, out, model=args.model)
    dur_ms = res.get("usage", {}).get("final_duration_ms", 0)
    print(f"[ARK AUDIO OK] {out} ({out.stat().st_size // 1024} KB, {dur_ms}ms)")


if __name__ == "__main__":
    main()
