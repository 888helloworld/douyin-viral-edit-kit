import argparse
import base64
import io
import os
import time
import requests
from PIL import Image

from secrets_loader import get_secret
import lint_spec

BASE = "https://your-keyframe-api-endpoint.example.com"


def detect_ext(raw):
    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return ".png", "PNG"
    if raw[:4] == b"RIFF" and raw[8:12] == b"WEBP":
        return ".webp", "WEBP"
    if raw.startswith(b"\xff\xd8\xff"):
        return ".jpg", "JPEG"
    return ".png", "UNKNOWN"


def save_resp(data, dst):
    item = data["data"][0]
    if "b64_json" in item and item["b64_json"]:
        raw = base64.b64decode(item["b64_json"])
    elif "url" in item and item["url"]:
        raw = requests.get(item["url"], timeout=60).content
    else:
        raise RuntimeError(f"Unexpected response payload: {str(data)[:250]}")

    orig_ext, orig_fmt = detect_ext(raw)
    im = Image.open(io.BytesIO(raw))
    sz = im.size
    os.makedirs(os.path.dirname(os.path.abspath(dst)), exist_ok=True)

    # 严格原图直存：不经过 PIL 二次重编码压缩；若目标后缀与原图格式不同，自动对齐为原图后缀保无损
    dst_root, dst_ext = os.path.splitext(dst)
    final_dst = dst
    if dst_ext.lower() != orig_ext and not (dst_ext.lower() == ".jpeg" and orig_ext == ".jpg"):
        final_dst = dst_root + orig_ext

    with open(final_dst, "wb") as f:
        f.write(raw)
    return sz, final_dst, orig_fmt, len(raw)


def main():
    ap = argparse.ArgumentParser(description="Generate high-fidelity AI keyframe via GPT Image 2.5 relay API")
    ap.add_argument("--prompt", required=True, help="Image generation prompt")
    ap.add_argument("--ref", nargs="*", default=[], help="Optional reference image path(s)")
    ap.add_argument("--out", required=True, help="Output jpg/png path")
    ap.add_argument("--size", default="1024x1536", help="Image size (default 1024x1536 vertical)")
    ap.add_argument("--model", default="gpt-image-2.5", help="Model name")
    ap.add_argument("--api_key", default="", help="API Key（留空则自动读环境变量 AI_KEYFRAME_API_KEY 或 secrets.json）")
    ap.add_argument("--skip_lint", action="store_true", help="跳过提示词合规预检")
    args = ap.parse_args()

    if not args.skip_lint:
        issues = lint_spec.check_prompt_minor(args.prompt) + lint_spec.check_text(args.prompt, "AI首帧Prompt")
        if issues and lint_spec.report(issues, "AI首帧合规预检") != 0:
            raise SystemExit("⛔ AI首帧提示词触发合规规则，已拦截出图！请修改后重试（调试可加 --skip_lint）。")

    hdr = {"Authorization": f"Bearer {get_secret('AI_KEYFRAME_API_KEY', args.api_key)}"}

    for attempt in range(4):
        try:
            if args.ref:
                opened = []
                files = []
                try:
                    for rp in args.ref:
                        f = open(rp, "rb")
                        opened.append(f)
                        field = "image[]" if len(args.ref) > 1 else "image"
                        ext = os.path.splitext(rp)[1].lower()
                        mime = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
                        files.append((field, (os.path.basename(rp), f, mime)))
                    r = requests.post(
                        f"{BASE}/v1/images/edits",
                        headers=hdr,
                        data={"model": args.model, "prompt": args.prompt, "size": args.size},
                        files=files,
                        timeout=150,
                    )
                finally:
                    for f in opened:
                        f.close()
            else:
                r = requests.post(
                    f"{BASE}/v1/images/generations",
                    headers={**hdr, "Content-Type": "application/json"},
                    json={"model": args.model, "prompt": args.prompt, "size": args.size, "n": 1},
                    timeout=150,
                )

            if r.status_code == 200:
                sz, final_dst, orig_fmt, nbytes = save_resp(r.json(), args.out)
                print(f"OK {final_dst} size={sz} fmt={orig_fmt} bytes={nbytes} ({nbytes/1024/1024:.2f}MB)")
                return
            elif r.status_code in (429, 500, 502, 503, 504):
                wait = 6 + attempt * 5
                print(f"[retry {attempt+1}] HTTP {r.status_code}, sleeping {wait}s...")
                time.sleep(wait)
            else:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:300]}")
        except requests.RequestException as e:
            wait = 6 + attempt * 5
            print(f"[net retry {attempt+1}] {e}, sleeping {wait}s...")
            time.sleep(wait)
    raise SystemExit("Failed after 4 retries")


if __name__ == "__main__":
    main()
