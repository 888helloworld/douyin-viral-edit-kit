#!/usr/bin/env python3
"""
gen_ai_cover.py - 示例品牌抖音/YouTube 爆款 AI 封面直出脚本（OpenAI-compatible Image API）
铁律：
1. 原始字节流无损直存（.png），严禁二次有损压缩；
2. 人物/产品主体与 AI 直接渲染的吸睛大字全部锁定在画面正中安全区（竖屏 9:16 中央 3:4 区域），防止抖音主页/信息流上下裁剪；
3. 支持传 1~N 张精选实拍参考图走 /v1/images/edits，确保产品包装、礼盒文字与人物 100% 准确不乱码；
4. 加 --sync_archive 自动同步复制到 <WORKSPACE_DIR>/已剪好的/。
"""
import argparse
import base64
import json
import os
import shutil
import sys
import urllib.request
import urllib.error

from secrets_loader import get_secret
import lint_spec

API_BASE = "https://your-image-api-endpoint.example.com"
DEFAULT_MODEL = "gpt-image-codex"
ARCHIVE_DIR = r"<WORKSPACE_DIR>\已剪好的"


def build_viral_cover_prompt(title_main: str, title_sub: str, scene_desc: str, style_hint: str = "") -> str:
    extra = f" {style_hint}" if style_hint else ""
    return (
        "Vertical 9:16 high-CTR Douyin viral short-video cover poster built STRICTLY from the provided real reference photo(s). "
        "STRICT PACKAGING FIDELITY (HIGHEST PRIORITY): Keep the EXACT real product packaging, boxes, pouches, shapes, colors, cartoon mascots, "
        "and printed Chinese brand text from the reference photo(s) 100% unchanged and faithful. "
        "DO NOT invent, hallucinate, redraw, redesign, or add ANY non-existent boxes, pouches, or extra packaging that are not in the reference photo(s). "
        "DO NOT print descriptive prompt words onto the packaging. Only enhance lighting, sharpness, framing, and clean festive background depth. "
        f"Scene & Layout: {scene_desc}. "
        "CRITICAL COMPOSITION SAFE ZONE: Keep the main real product/subject and ALL typography strictly centered "
        "within the middle 65% vertical safe zone (leaving clean headroom at top 18% and bottom 17% so nothing gets cropped in 3:4 or 1:1 feeds). "
        "BOLD CLICKBAIT CHINESE TYPOGRAPHY (exact Chinese characters only, ZERO gibberish, maximum mobile thumb-stopping punch): "
        f"Main huge headline centered below/around subject: 「{title_main}」 in ultra-bold heavy Chinese sans-serif font, high-contrast vivid red/gold fill with thick crisp pure white outer stroke and strong drop shadow; "
        f"Secondary punchy pill-badge subtitle right beneath it: 「{title_sub}」 in crisp extra-bold dark text inside a vibrant bright yellow rounded pill banner with thick white border. "
        "Ultra-sharp focus, vivid appetizing warm lighting, zero extra watermarks, zero tiny unreadable text."
        f"{extra}"
    )


def multipart_post(url: str, fields: dict, files: list, api_key: str, timeout: int = 180) -> bytes:
    boundary = "----AntigravityCoverBoundary7MA4YWxkTrZu0gW"
    body = bytearray()
    for k, v in fields.items():
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{k}"\r\n\r\n'.encode())
        body.extend(f"{v}\r\n".encode("utf-8"))
    for field_name, filepath in files:
        fname = os.path.basename(filepath)
        ext = os.path.splitext(fname)[1].lower()
        ctype = "image/png" if ext == ".png" else ("image/webp" if ext == ".webp" else "image/jpeg")
        with open(filepath, "rb") as f:
            data = f.read()
        body.extend(f"--{boundary}\r\n".encode())
        body.extend(f'Content-Disposition: form-data; name="{field_name}"; filename="{fname}"\r\n'.encode("utf-8"))
        body.extend(f"Content-Type: {ctype}\r\n\r\n".encode())
        body.extend(data)
        body.extend(b"\r\n")
    body.extend(f"--{boundary}--\r\n".encode())

    req = urllib.request.Request(
        url,
        data=bytes(body),
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def json_post(url: str, payload: dict, api_key: str, timeout: int = 180) -> bytes:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def extract_image_bytes(raw_resp: bytes) -> bytes:
    obj = json.loads(raw_resp.decode("utf-8"))
    item = obj["data"][0]
    if "b64_json" in item and item["b64_json"]:
        return base64.b64decode(item["b64_json"])
    if "url" in item and item["url"]:
        with urllib.request.urlopen(item["url"], timeout=120) as r:
            return r.read()
    raise RuntimeError(f"Unexpected API response: {str(obj)[:400]}")


def detect_ext(img_bytes: bytes) -> str:
    if img_bytes[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if img_bytes[:3] == b"\xff\xd8\xff":
        return ".jpg"
    if img_bytes[:4] == b"RIFF" and img_bytes[8:12] == b"WEBP":
        return ".webp"
    return ".png"


def main():
    ap = argparse.ArgumentParser(description="Generate viral Douyin/YouTube AI cover via OpenAI-compatible Image API")
    ap.add_argument("--title1", default="", help="Main headline text rendered by AI")
    ap.add_argument("--title2", default="", help="Subtitle pill text rendered by AI")
    ap.add_argument("--scene", default="", help="Visual scene description")
    ap.add_argument("--prompt", default="", help="Full custom prompt (overrides title1/title2/scene)")
    ap.add_argument("--ref", action="append", default=[], help="Reference image path(s), repeatable")
    ap.add_argument("--out", required=True, help="Output lossless image path (.png)")
    ap.add_argument("--size", default="1024x1536", help="Image size (default 1024x1536 vertical)")
    ap.add_argument("--model", default=DEFAULT_MODEL, help=f"Model ID (default {DEFAULT_MODEL})")
    ap.add_argument("--api_base", default=API_BASE)
    ap.add_argument("--api_key", default="", help="API Key（留空则自动读环境变量 AI_COVER_API_KEY 或 secrets.json）")
    ap.add_argument("--sync_archive", action="store_true", help="Copy lossless cover to 已剪好的/")
    ap.add_argument("--skip_lint", action="store_true", help="跳过封面标题违禁词预检")
    ap.add_argument("--allow_no_ref", action="store_true", help="允许不传实拍参考图（默认禁止，防止 AI 乱编不存在的包装）")
    args = ap.parse_args()

    if not args.skip_lint:
        issues = []
        if args.title1:
            issues += lint_spec.check_text(args.title1, "封面主标题")
        if args.title2:
            issues += lint_spec.check_text(args.title2, "封面副标题")
        if args.prompt:
            issues += lint_spec.check_text(args.prompt, "封面Prompt")
            issues += lint_spec.check_prompt_minor(args.prompt)
        if issues and lint_spec.report(issues, "AI封面合规预检") != 0:
            raise SystemExit("⛔ 封面标题/提示词触发违禁词，已拦截出图！请修改后重试（调试可加 --skip_lint）。")

    api_key = get_secret("AI_COVER_API_KEY", args.api_key)
    prompt = args.prompt.strip() or build_viral_cover_prompt(args.title1, args.title2, args.scene)
    refs = [os.path.abspath(r) for r in args.ref if r and os.path.exists(r)]
    if not refs and not args.allow_no_ref:
        raise SystemExit("⛔ 封面必须传入真实合焦实拍参考图（--ref），严禁纯文生图乱编不存在的产品包装！（如确认纯氛围无产品可加 --allow_no_ref）")

    if refs:
        url = args.api_base.rstrip("/") + "/v1/images/edits"
        field_name = "image[]" if len(refs) > 1 else "image"
        files = [(field_name, r) for r in refs]
        raw = multipart_post(
            url,
            {"model": args.model, "prompt": prompt, "size": args.size},
            files,
            api_key,
        )
    else:
        url = args.api_base.rstrip("/") + "/v1/images/generations"
        raw = json_post(
            url,
            {"model": args.model, "prompt": prompt, "size": args.size},
            api_key,
        )

    img_bytes = extract_image_bytes(raw)
    real_ext = detect_ext(img_bytes)
    out_path = os.path.abspath(args.out)
    base, cur_ext = os.path.splitext(out_path)
    if cur_ext.lower() != real_ext:
        out_path = base + real_ext
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "wb") as f:
        f.write(img_bytes)

    size_kb = len(img_bytes) / 1024.0
    print(f"[OK] AI 爆款无损封面已直存: {out_path} ({size_kb:.1f} KB, raw {real_ext})")

    if args.sync_archive:
        os.makedirs(ARCHIVE_DIR, exist_ok=True)
        dst = os.path.join(ARCHIVE_DIR, os.path.basename(out_path))
        shutil.copy2(out_path, dst)
        print(f"[OK] 已同步至归档库: {dst}")


if __name__ == "__main__":
    main()
