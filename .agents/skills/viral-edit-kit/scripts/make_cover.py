#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
make_cover.py — 抖音爆款高点击率短视频封面图生成器 (v3.0 居中精致高转化版)
核心升级（2026-11-20）：
1. 黄金居中构图：默认 y_center=1180（主页 3:4 瀑布流正中偏下），完整避开宝宝五官与吸管动作，视觉重心直击焦点；
2. 方正硬朗字体：默认「方正粗黑宋简体」（横平竖直、高清晰、带品质感，告别圆润微商感）；
3. 精致细描边 + 柔光暗带：放弃 22px 死白厚描边，改用 6px 精致深炭描边 + 轻柔高斯投影 + 局部微暗柔光带，小图极清晰、大屏极高级；
4. 自动关键词明黄高亮：主标题支持 `[词]` 标记明黄撞色高亮（不标时自动识别高转化词如 白开水/赠品杯/两桶/暖气房/示例酱体/供暖 等）；
5. 简洁无框色条副标题：高饱和暖红/琥珀橙纤细圆角条 + 纯白字，无多余粗白边框；
6. 自动采用无字幕干净底帧 (*_clean_frame.jpg)，加 --sync_archive 自动同步至 已剪好的/。
"""

import os
import re
import sys
import argparse
import subprocess
import shutil
from PIL import Image, ImageDraw, ImageFilter, ImageFont

AUTO_HIGHLIGHT_WORDS = [
    "白开水", "赠品杯", "大杯子", "拍两桶", "两桶", "42条", "示例食品", "示例酱体",
    "暖气房", "供暖", "鲜果", "0添加", "抢着喝", "主动喝", "白送", "值了", "刚需"
]


def extract_frame(video_path: str, timestamp: float, out_img_path: str):
    """从视频中精确截取单帧"""
    cmd = [
        "ffmpeg", "-y",
        "-ss", str(timestamp),
        "-i", video_path,
        "-vframes", "1",
        "-q:v", "2",
        out_img_path
    ]
    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    if res.returncode != 0 or not os.path.exists(out_img_path):
        raise RuntimeError(f"FFmpeg 截帧失败: {video_path} at {timestamp}s")


def get_square_viral_font(custom_font: str = "") -> str:
    """获取方正硬朗、简体中文 100% 完整的爆款封面字体（默认方正粗黑宋简体）"""
    candidates = [
        custom_font,
        r"C:\Windows\Fonts\方正粗黑宋简体.ttf",
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts\SourceHanSansCN-Heavy.otf"),
        r"C:\Windows\Fonts\Source Han Serif SC Heavy (TrueType).ttf",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf"
    ]
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return "C:/Windows/Fonts/simhei.ttf"


def fit_font(font_file: str, text: str, max_size: int, max_width: int) -> ImageFont.FreeTypeFont:
    """Auto-shrink font size if text exceeds safe horizontal width."""
    sz = max_size
    while sz >= 48:
        f = ImageFont.truetype(font_file, sz)
        bb = f.getbbox(text)
        if (bb[2] - bb[0]) <= max_width:
            return f
        sz -= 4
    return ImageFont.truetype(font_file, 48)


def parse_highlight_segments(text: str, base_col=(255, 255, 255, 255), hi_col=(255, 224, 42, 255)):
    """解析 [高亮词] 语法；若无显式标记则自动高亮一个核心卖点词"""
    if "[" in text and "]" in text:
        segs = []
        for part in re.split(r"(\[[^\]]+\])", text):
            if not part:
                continue
            if part.startswith("[") and part.endswith("]"):
                segs.append((part[1:-1], hi_col))
            else:
                segs.append((part, base_col))
        return segs

    for kw in AUTO_HIGHLIGHT_WORDS:
        idx = text.find(kw)
        if idx != -1:
            segs = []
            if idx > 0:
                segs.append((text[:idx], base_col))
            segs.append((kw, hi_col))
            if idx + len(kw) < len(text):
                segs.append((text[idx + len(kw):], base_col))
            return segs
    return [(text, base_col)]


def draw_rich_text_line(
    img_size,
    y_top: int,
    segs,
    font: ImageFont.FreeTypeFont,
    stroke_w: int = 6,
    stroke_col=(24, 20, 18, 245)
):
    """渲染带精致细描边 + 柔光弥散投影的撞色单行大字"""
    full = "".join(t for t, _ in segs)
    bb = font.getbbox(full)
    tw, th = bb[2] - bb[0], bb[3] - bb[1]
    x0 = (img_size[0] - tw) // 2 - bb[0]
    y0 = y_top - bb[1]

    # Soft diffused shadow (prevents harsh muddy edges)
    sh = Image.new("RGBA", img_size, (0, 0, 0, 0))
    sh_d = ImageDraw.Draw(sh)
    sh_d.text(
        (x0 + 3, y0 + 5), full, font=font,
        fill=(0, 0, 0, 155),
        stroke_width=stroke_w + 2,
        stroke_fill=(0, 0, 0, 155)
    )
    sh = sh.filter(ImageFilter.GaussianBlur(6))

    tx = Image.new("RGBA", img_size, (0, 0, 0, 0))
    tx_d = ImageDraw.Draw(tx)
    cur_x = float(x0)
    for t, col in segs:
        tx_d.text(
            (cur_x, y0), t, font=font,
            fill=col, stroke_width=stroke_w, stroke_fill=stroke_col
        )
        cur_x += font.getlength(t)

    return Image.alpha_composite(sh, tx), th


def add_subtle_center_band(img: Image.Image, y_center: int, half_h: int = 215, peak_alpha: int = 100) -> Image.Image:
    """在文字区域背后叠加极轻的柔光暗带，保证不用粗描边也极高对比度"""
    w_box, h_box = img.size
    band = Image.new("RGBA", (w_box, h_box), (0, 0, 0, 0))
    bd = ImageDraw.Draw(band)
    for dy in range(-half_h, half_h + 1):
        yy = y_center + dy
        if 0 <= yy < h_box:
            a = int(peak_alpha * ((1.0 - abs(dy) / float(half_h)) ** 1.6))
            if a > 0:
                bd.line([(0, yy), (w_box, yy)], fill=(0, 0, 0, a))
    return Image.alpha_composite(img, band)


def render_viral_cover(
    bg_path: str,
    line1: str,
    line2: str,
    out_path: str,
    style: str = "capsule",
    font_path: str = "",
    font_size: int = 132,
    y_center: int = 1180,
    line_spacing: int = 26
):
    """渲染高点击率抖音封面 v3.0（居中构图 + 方正粗黑宋 + 6px 细描边 + 撞色/纤细色条）"""
    font_file = get_square_viral_font(font_path)
    img = Image.open(bg_path).convert("RGBA")
    w_box, h_box = img.size
    safe_w = w_box - 104

    clean_l1 = line1.replace("[", "").replace("]", "")
    clean_l2 = line2.replace("[", "").replace("]", "")

    if style == "capsule" and clean_l2:
        f1 = fit_font(font_file, clean_l1, font_size, safe_w)
        f2 = fit_font(font_file, clean_l2, max(62, int(round(font_size * 0.64))), safe_w - 72)

        b1 = f1.getbbox(clean_l1)
        h1 = b1[3] - b1[1]

        b2 = f2.getbbox(clean_l2)
        w2, h2 = b2[2] - b2[0], b2[3] - b2[1]

        pad_x, pad_y = 36, 16
        pill_w, pill_h = w2 + pad_x * 2, h2 + pad_y * 2
        total_h = h1 + line_spacing + pill_h
        start_y = y_center - total_h // 2

        img = add_subtle_center_band(img, y_center, half_h=max(200, total_h // 2 + 90), peak_alpha=105)

        # Line 1: Pure White + Auto Yellow Highlight + 6px Crisp Dark Stroke
        segs1 = parse_highlight_segments(line1)
        layer1, _ = draw_rich_text_line((w_box, h_box), start_y, segs1, f1, stroke_w=6)
        img = Image.alpha_composite(img, layer1)

        # Line 2: Slim Clean Douyin Coral-Red Pill (NO heavy white border!)
        px0 = (w_box - pill_w) // 2
        py0 = start_y + h1 + line_spacing
        radius = min(pill_h // 2, 18)

        sh = Image.new("RGBA", (w_box, h_box), (0, 0, 0, 0))
        sh_d = ImageDraw.Draw(sh)
        sh_d.rounded_rectangle((px0 + 3, py0 + 6, px0 + pill_w + 3, py0 + pill_h + 6), radius=radius, fill=(0, 0, 0, 125))
        sh = sh.filter(ImageFilter.GaussianBlur(6))
        img = Image.alpha_composite(img, sh)

        ov = Image.new("RGBA", (w_box, h_box), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        od.rounded_rectangle((px0, py0, px0 + pill_w, py0 + pill_h), radius=radius, fill=(232, 44, 48, 240))
        od.text((px0 + pad_x - b2[0], py0 + pad_y - b2[1]), clean_l2, font=f2, fill=(255, 255, 255, 255))
        img = Image.alpha_composite(img, ov)

    else:
        # Native clean double-line white/yellow highlight with 6px crisp stroke
        raw_lines = [l for l in [line1, line2] if l]
        measures = []
        total_h = 0
        for i, rl in enumerate(raw_lines):
            cl = rl.replace("[", "").replace("]", "")
            sz_cap = font_size if i == 0 else max(76, int(round(font_size * 0.78)))
            f = fit_font(font_file, cl, sz_cap, safe_w)
            bb = f.getbbox(cl)
            th = bb[3] - bb[1]
            measures.append((rl, f, th))
            total_h += th + (line_spacing if i > 0 else 0)

        img = add_subtle_center_band(img, y_center, half_h=max(200, total_h // 2 + 90), peak_alpha=100)
        cur_y = y_center - total_h // 2
        for rl, f, th in measures:
            segs = parse_highlight_segments(rl)
            layer, _ = draw_rich_text_line((w_box, h_box), cur_y, segs, f, stroke_w=6)
            img = Image.alpha_composite(img, layer)
            cur_y += th + line_spacing

    final_img = img.convert("RGB")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    if out_path.lower().endswith(".png"):
        final_img.save(out_path, format="PNG", compress_level=1)
    else:
        final_img.save(out_path, quality=100, subsampling=0)


def main():
    parser = argparse.ArgumentParser(description="生成抖音爆款高点击率封面图 (v3.0 居中精致版)")
    parser.add_argument("--video", default="", help="成片或原素材 MP4 路径")
    parser.add_argument("--image", default="", help="直接使用无字幕干净底帧图片路径（推荐，避免与成片字幕重叠）")
    parser.add_argument("--time", type=float, default=19.4, help="截帧时间点(秒，仅 --video 时有效)")
    parser.add_argument("--line1", required=True, help="第一行主标题（可用 [词] 指定明黄高亮）")
    parser.add_argument("--line2", default="", help="第二行副标题/纤细色条")
    parser.add_argument("--style", choices=["capsule", "classic", "native"], default="capsule", help="封面风格：capsule(居中白黄+无框红条) / native|classic(纯原生双行白黄撞色)")
    parser.add_argument("--out", default="", help="输出封面图片路径")
    parser.add_argument("--y_center", type=int, default=1180, help="主标题中心 Y 坐标 (默认 1180，居中偏下避开五官)")
    parser.add_argument("--fontsize", type=int, default=132, help="主标题最大字号 (默认 132，超宽自动微缩)")
    parser.add_argument("--font", default="", help="中文字体路径（默认方正粗黑宋简体）")
    parser.add_argument("--sync_archive", action="store_true", help="是否自动同步复制到 已剪好的/")

    args = parser.parse_args()

    if not args.image and not args.video:
        print("[ERROR] 必须提供 --image 或 --video")
        sys.exit(1)

    tmp_frame = ""
    if args.image:
        bg_path = os.path.abspath(args.image)
        if not os.path.exists(bg_path):
            print(f"[ERROR] 找不到底图文件: {bg_path}")
            sys.exit(1)
        default_base = os.path.splitext(os.path.basename(bg_path))[0].replace("_clean_frame", "")
        default_dir = os.path.dirname(bg_path)
    else:
        video_path = os.path.abspath(args.video)
        if not os.path.exists(video_path):
            print(f"[ERROR] 找不到视频文件: {video_path}")
            sys.exit(1)
        default_base = os.path.splitext(os.path.basename(video_path))[0]
        default_dir = os.path.dirname(video_path)
        sibling_clean_png = os.path.join(default_dir, f"{default_base}_clean_frame.png")
        sibling_clean_jpg = os.path.join(default_dir, f"{default_base}_clean_frame.jpg")
        if os.path.exists(sibling_clean_png):
            bg_path = sibling_clean_png
            print(f"[Info] 自动采用无字幕无损底帧: {bg_path}")
        elif os.path.exists(sibling_clean_jpg):
            bg_path = sibling_clean_jpg
            print(f"[Info] 自动采用无字幕干净底帧: {bg_path}")
        else:
            bg_path = ""

    out_path = os.path.abspath(args.out) if args.out else os.path.join(default_dir, f"{default_base}_封面.png")

    try:
        if not bg_path:
            tmp_frame = out_path + ".tmp_frame.png"
            extract_frame(os.path.abspath(args.video), args.time, tmp_frame)
            bg_path = tmp_frame

        render_viral_cover(
            bg_path=bg_path,
            line1=args.line1,
            line2=args.line2,
            out_path=out_path,
            style=args.style,
            font_path=args.font,
            font_size=args.fontsize,
            y_center=args.y_center
        )
        print(f"[OK] 封面图已生成 ({args.style}): {out_path}")

        if args.sync_archive:
            archive_dir = "<WORKSPACE_DIR>/已剪好的"
            if os.path.exists(archive_dir):
                archive_out = os.path.join(archive_dir, os.path.basename(out_path))
                shutil.copy2(out_path, archive_out)
                print(f"[OK] 封面已同步至归档库: {archive_out}")

    finally:
        if tmp_frame and os.path.exists(tmp_frame):
            try:
                os.remove(tmp_frame)
            except Exception:
                pass


if __name__ == "__main__":
    main()
