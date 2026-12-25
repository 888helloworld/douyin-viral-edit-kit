"""
Master-Grade Douyin Viral Renderer + ffprobe & 2fps Audit Sheet Generator (v2.2).
Features:
  - 60fps ultra-smooth rendering (iPhone native 60fps HEVC HDR source preserved)
  - Hardware GPU NVENC encoding + CUDA decode (with automatic CPU libx264 fallback) + AQ anti-banding
  - Transparent _sdr_cache SDR mezzanine lookup (3-5x speedup, skips repeated 4K HDR tonemap)
  - Built-in pre-render compliance & craft lint (lint_spec.py, bypass with --skip_lint)
  - In-engine libvidstab video stabilization for hand-held footage ("stabilize": true)
  - Speed adjustment ("speed") + 3-segment smooth "speed_ramp" + multi-motion ("push"/"pull"/"crash_zoom"/"pan_*")
  - Side-by-side split screen ("split_h") + multi-transition ("fade" | "smoothleft" | "wipeleft" | "dissolve")
  - 4 distinct food/maternal color presets (A/B/C/D) + Hable HDR->SDR BT.709 tone mapping
  - Default font: Source Han Sans CN Heavy, 76px, 2.8px outline; highlight-preserving line splitting
  - Broadcast voice chain (-14 LUFS); pure voiceover (no BGM mixed when audio_wav is provided)
  - Compliant rounded PIP popup cards ("popups") + clean subtitle-free cover frame export ("cover_time")
  - Matrix anti-duplication ("anti_dup": pitch shift + subtle film grain) + auto-cleanup

Usage:
  python render_viral.py --spec "./_work_cut/job_spec.json" [--draft] [--skip_lint]
"""
import argparse, json, math, os, re, shutil, subprocess, sys
from PIL import Image, ImageDraw, ImageFilter, ImageFont
import lint_spec


def find_ui_font(preferred: str = "") -> str:
    candidates = [
        preferred,
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts\SourceHanSansCN-Heavy.otf"),
        os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts\SourceHanSansCN-Bold.otf"),
        r"C:\Windows\Fonts\Source Han Serif SC Heavy (TrueType).ttf",
        r"C:\Windows\Fonts\msyhbd.ttc",
        r"C:\Windows\Fonts\simhei.ttf",
    ]
    for p in candidates:
        if p and os.path.exists(p):
            return p
    return r"C:\Windows\Fonts\simhei.ttf"


def render_badge_png(badge: dict, idx: int, work_dir: str):
    """Render a sleek rounded sell-point pill/card badge as RGBA PNG."""
    text = str(badge.get('text', '')).strip()
    style = badge.get('style', 'pill_green')
    fontsize = int(badge.get('fontsize', 38 if style != 'price_gold' else 44))
    font_path = find_ui_font(badge.get('font', ''))
    font = ImageFont.truetype(font_path, fontsize)

    # Style palette: (bg_rgba, border_rgba, text_rgba)
    palettes = {
        'pill_green': ((22, 118, 66, 225), (255, 255, 255, 220), (255, 255, 255, 255)),
        'price_gold': ((235, 24, 38, 238), (255, 230, 80, 255), (255, 245, 160, 255)),
        'alert_red':  ((220, 20, 35, 235), (255, 255, 255, 240), (255, 255, 255, 255)),
        'dark_glass': ((18, 18, 22, 200), (255, 220, 90, 220), (255, 255, 255, 255)),
    }
    bg_c, bd_c, tx_c = palettes.get(style, palettes['pill_green'])

    bbox = font.getbbox(text)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    pad_x, pad_y = 32, 18
    w, h = tw + pad_x * 2, th + pad_y * 2
    radius = min(h // 2, 26)

    canvas = Image.new('RGBA', (w + 16, h + 16), (0, 0, 0, 0))
    # Subtle drop shadow
    sh = Image.new('RGBA', canvas.size, (0, 0, 0, 0))
    sh_d = ImageDraw.Draw(sh)
    sh_d.rounded_rectangle((10, 12, 10 + w, 12 + h), radius=radius, fill=(0, 0, 0, 120))
    sh = sh.filter(ImageFilter.GaussianBlur(5))
    canvas.alpha_composite(sh)

    draw = ImageDraw.Draw(canvas)
    draw.rounded_rectangle((4, 4, 4 + w, 4 + h), radius=radius, fill=bg_c, outline=bd_c, width=3)
    draw.text((4 + pad_x - bbox[0], 4 + pad_y - bbox[1]), text, font=font, fill=tx_c)

    out = os.path.join(work_dir, f'_badge_{idx}.png')
    canvas.save(out)
    return out, canvas.width, canvas.height


def generate_default_arrow_png(work_dir: str, target_w: int = 185, angle: float = -28.0):
    """Draw a sleek, tapered, 4x-supersampled CTA arrow (no blocky stem)."""
    ss = 4
    w, h = 260 * ss, 130 * ss
    im = Image.new('RGBA', (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    # Sleek tapered & slightly swept arrowhead (right-pointing before rotation)
    inner_pts = [
        (24 * ss, 72 * ss),
        (100 * ss, 62 * ss),
        (168 * ss, 56 * ss),
        (152 * ss, 30 * ss),
        (238 * ss, 65 * ss),
        (152 * ss, 100 * ss),
        (168 * ss, 74 * ss),
        (100 * ss, 74 * ss),
    ]
    # Crisp thin white outer stroke via dilated alpha
    mask = Image.new('L', (w, h), 0)
    ImageDraw.Draw(mask).polygon(inner_pts, fill=255)
    stroke_r = 4 * ss
    outline_mask = mask.filter(ImageFilter.MaxFilter(stroke_r * 2 + 1))
    im.paste(Image.new('RGBA', (w, h), (255, 255, 255, 255)), (0, 0), outline_mask)
    im.paste(Image.new('RGBA', (w, h), (242, 32, 48, 255)), (0, 0), mask)

    scale_h = max(12, int(round((h / ss) * target_w / (w / ss))))
    im = im.resize((target_w, scale_h), Image.LANCZOS)

    shadow = Image.new('RGBA', (im.width + 24, im.height + 24), (0, 0, 0, 0))
    sh_alpha = im.split()[-1].point(lambda v: int(v * 0.45))
    sh_layer = Image.new('RGBA', im.size, (0, 0, 0, 255))
    sh_layer.putalpha(sh_alpha)
    shadow.paste(sh_layer, (10, 12), sh_layer)
    shadow = shadow.filter(ImageFilter.GaussianBlur(4))
    shadow.alpha_composite(im, (4, 4))

    rot = shadow.rotate(-angle, resample=Image.BICUBIC, expand=True)
    out = os.path.join(work_dir, f'_arrow_auto_{int(angle)}_{target_w}.png')
    rot.save(out)
    return out, rot.width, rot.height


def prep_arrow(src: str, work_dir: str, target_w: int = 210, angle: float = 33.0,
               stroke: int = 6):
    """Turn any CTA arrow PNG into a readable sticker with drop shadow."""
    im = Image.open(src).convert('RGBA')
    bbox = im.getbbox()
    if bbox:
        im = im.crop(bbox)
    w = max(24, int(target_w))
    h = max(12, int(round(im.height * w / im.width)))
    im = im.resize((w, h), Image.LANCZOS)
    alpha = im.split()[-1]

    pad = stroke * 2
    big = Image.new('L', (w + pad * 2, h + pad * 2), 0)
    big.paste(alpha, (pad, pad))
    dil = big.filter(ImageFilter.MaxFilter(stroke * 2 + 1))

    base = Image.new('RGBA', big.size, (0, 0, 0, 0))
    base.paste(Image.new('RGBA', big.size, (255, 255, 255, 255)), (0, 0), dil)

    shadow = Image.new('RGBA', big.size, (0, 0, 0, 0))
    shadow.putalpha(dil.point(lambda v: int(v * 0.55)))
    shadow = shadow.filter(ImageFilter.GaussianBlur(6))

    canvas = Image.new('RGBA', (big.width + 36, big.height + 40), (0, 0, 0, 0))
    canvas.alpha_composite(shadow, (16, 20))
    canvas.alpha_composite(base, (2, 2))

    rot = canvas.rotate(-angle, resample=Image.BICUBIC, expand=True)
    out = os.path.join(work_dir, f'_arrow_{int(angle)}_{w}.png')
    rot.save(out)
    return out, rot.width, rot.height


def prep_popup_card(src: str, work_dir: str, idx: int, target_w: int = 740,
                    max_h: int = 840, crop_box=None, radius: int = 28, border: int = 10):
    """Turn a compliant product/ingredient image into a rounded PIP card with white border & drop shadow."""
    im = Image.open(src).convert('RGBA')
    if crop_box and len(crop_box) == 4:
        cw, ch = im.size
        x0 = max(0, int(round(cw * float(crop_box[0]))))
        y0 = max(0, int(round(ch * float(crop_box[1]))))
        x1 = min(cw, int(round(cw * float(crop_box[2]))))
        y1 = min(ch, int(round(ch * float(crop_box[3]))))
        if x1 > x0 + 10 and y1 > y0 + 10:
            im = im.crop((x0, y0, x1, y1))

    w = int(target_w)
    h = int(round(im.height * w / im.width))
    if h > max_h:
        h = int(max_h)
        w = int(round(im.width * h / im.height))
    im = im.resize((w, h), Image.LANCZOS)

    # Rounded mask for inner image
    inner_mask = Image.new('L', (w, h), 0)
    d_in = ImageDraw.Draw(inner_mask)
    d_in.rounded_rectangle([0, 0, w - 1, h - 1], radius=radius, fill=255)

    # White border frame
    bw, bh = w + border * 2, h + border * 2
    border_mask = Image.new('L', (bw, bh), 0)
    d_bd = ImageDraw.Draw(border_mask)
    d_bd.rounded_rectangle([0, 0, bw - 1, bh - 1], radius=radius + border, fill=255)

    card = Image.new('RGBA', (bw, bh), (0, 0, 0, 0))
    card.paste(Image.new('RGBA', (bw, bh), (255, 255, 255, 255)), (0, 0), border_mask)
    card.paste(im, (border, border), inner_mask)

    # Drop shadow canvas
    pad = 36
    cw_tot, ch_tot = bw + pad * 2, bh + pad * 2
    shadow = Image.new('RGBA', (cw_tot, ch_tot), (0, 0, 0, 0))
    sh_alpha = border_mask.point(lambda v: int(v * 0.52))
    sh_layer = Image.new('RGBA', (bw, bh), (0, 0, 0, 255))
    sh_layer.putalpha(sh_alpha)
    shadow.paste(sh_layer, (pad, pad + 12), sh_layer)
    shadow = shadow.filter(ImageFilter.GaussianBlur(14))
    shadow.alpha_composite(card, (pad, pad))

    out = os.path.join(work_dir, f'_popup_card_{idx}.png')
    shadow.save(out)
    return out, shadow.width, shadow.height


# 4 genuinely distinct food/maternal color grading presets
COLOR_PRESETS = {
    # A: Warm Amber Appetite (classic food warmth + lively pear green)
    'A': "selectivecolor=reds='0.14 -0.15 0.04 -0.13':yellows='-0.02 0.01 0.06 -0.03',colorbalance=rm=0.003:gm=0.006:bm=-0.008,eq=saturation=0.96:brightness=0.012:contrast=1.01",
    # B: Clean Bright Maternal (crisper whites, gentle rosy skin tone)
    'B': "selectivecolor=reds='0.12 -0.12 0.03 -0.10':yellows='-0.03 0.00 0.04 -0.02',colorbalance=rm=0.004:gm=0.004:bm=-0.003,eq=saturation=0.98:brightness=0.020:contrast=1.02",
    # C: Rich Macro Contrast (deeper amber syrup shine for close-up pours/pulls)
    'C': "selectivecolor=reds='0.16 -0.16 0.06 -0.14':yellows='-0.01 0.02 0.08 -0.04',colorbalance=rm=0.006:gm=0.005:bm=-0.012,eq=saturation=1.03:brightness=0.006:contrast=1.05",
    # D: Soft Natural Film (gentle pastel warmth for emotional baby close-ups)
    'D': "selectivecolor=reds='0.10 -0.10 0.03 -0.08':yellows='-0.02 0.01 0.05 -0.02',colorbalance=rm=0.005:gm=0.007:bm=-0.006,eq=saturation=0.93:brightness=0.016:contrast=0.99",
    # G: Crystal Candy Gloss (vibrant juicy fruit color + crisp specular sheen, neutral-cool skin/hands)
    'G': "selectivecolor=reds='0.06 -0.04 -0.06 -0.08':greens='-0.10 0.08 -0.06 -0.04':yellows='0.06 -0.02 -0.10 0.0',colorbalance=rm=-0.022:gm=-0.004:bm=0.032:rh=-0.015:gh=0.0:bh=0.020,curves=m='0/0 0.25/0.22 0.55/0.57 0.80/0.86 1/1',eq=saturation=1.14:brightness=0.014:contrast=1.07:gamma=1.01,unsharp=5:5:0.45:3:3:0.15",
}


def resolve_color_preset(variant: str) -> str:
    v = str(variant or 'A').strip().upper()
    if v in COLOR_PRESETS:
        return COLOR_PRESETS[v]
    # Map e.g. "F_smooth" or "E" deterministically to A/B/C/D so variants stay visually distinct
    keys = list(COLOR_PRESETS.keys())
    picked = keys[sum(ord(c) for c in v) % len(keys)]
    print(f"[Info] Variant '{variant}' mapped to color preset '{picked}'.")
    return COLOR_PRESETS[picked]


_COLOR_CACHE = {}


def resolve_sdr_proxy(src_dir: str, rel_fn: str) -> tuple:
    """If a pre-transcoded SDR mezzanine exists in <src_dir>/_sdr_cache/<stem>.mp4 and is up to date,
    return (proxy_path, True); otherwise return (original_full_path, False).
    """
    orig = rel_fn if os.path.isabs(rel_fn) else os.path.join(src_dir, rel_fn)
    if os.path.isabs(rel_fn):
        return orig, False
    stem = os.path.splitext(rel_fn)[0]
    proxy = os.path.join(src_dir, '_sdr_cache', stem + '.mp4')
    if os.path.exists(proxy) and os.path.exists(orig):
        try:
            if os.path.getmtime(proxy) >= os.path.getmtime(orig) and os.path.getsize(proxy) > 10000:
                return proxy, True
        except Exception:
            pass
    return orig, False


def color_prefix(path: str, is_sdr_proxy: bool = False) -> str:
    """Normalize iPhone HDR (HLG/PQ), P3 gamut and full-range footage to SDR BT.709.
    Uses Hable tonemap (desat=0) to preserve rich amber pear-paste colors without highlight clipping.
    Cached per file to avoid redundant ffprobe calls.
    """
    if is_sdr_proxy:
        return ''
    if path in _COLOR_CACHE:
        return _COLOR_CACHE[path]
    try:
        out = subprocess.check_output(
            ['ffprobe', '-v', 'error', '-select_streams', 'v:0',
             '-show_entries', 'stream=color_range,color_space,color_transfer,color_primaries,pix_fmt',
             '-of', 'json', path], text=True, encoding='utf-8', errors='replace')
        st = json.loads(out)['streams'][0]
    except Exception:
        _COLOR_CACHE[path] = ''
        return ''
    trc = (st.get('color_transfer') or '').lower()
    pri = (st.get('color_primaries') or '').lower()
    rng = (st.get('color_range') or '').lower()
    mat = (st.get('color_space') or '').lower()
    pix = (st.get('pix_fmt') or '').lower()

    if trc in ('arib-std-b67', 'smpte2084'):  # HLG / PQ HDR
        res = ('zscale=t=linear:npl=100,format=gbrpf32le,zscale=p=bt709,'
               'tonemap=hable:desat=0,zscale=t=bt709:m=bt709:r=tv,')
    elif rng == 'pc' or pri in ('smpte432', 'bt2020') or '10le' in pix:
        mat = mat if mat in ('smpte170m', 'bt470bg') else 'bt709'
        p_in = pri if pri in ('smpte432', 'bt2020', 'bt709') else 'bt709'
        res = (f"zscale=rin={'full' if rng == 'pc' else 'tv'}:min={mat}:pin={p_in}:tin=bt709:"
               'r=tv:m=bt709:p=bt709:t=bt709,')
    else:
        res = ''
    _COLOR_CACHE[path] = res
    return res


def fmt_ass_ts(t: float) -> str:
    h = int(t // 3600)
    m = int((t % 3600) // 60)
    s = max(0.0, t % 60)
    return f'{h}:{m:02d}:{s:05.2f}'


def strip_ass_tags(txt: str) -> str:
    return re.sub(r'\{[^}]*\}', '', txt)


def visual_len(plain: str) -> float:
    return sum(1.0 if ord(c) > 127 else 0.55 for c in plain)


def _split_ass_preserving_tags(txt: str, split_plain_idx: int) -> tuple:
    """Split ASS text at plain-character index while preserving active {\\...} highlight tags."""
    tokens = re.split(r'(\{[^}]*\})', txt)
    p1_parts, p2_parts = [], []
    seen = 0
    in_p2 = False
    active_color_tag = ''
    for tok in tokens:
        if not tok:
            continue
        if tok.startswith('{') and tok.endswith('}'):
            if '\\c' in tok or '\\1c' in tok:
                active_color_tag = tok
            if in_p2:
                p2_parts.append(tok)
            else:
                p1_parts.append(tok)
            continue
        if in_p2:
            p2_parts.append(tok)
            continue
        if seen + len(tok) <= split_plain_idx:
            p1_parts.append(tok)
            seen += len(tok)
        else:
            cut = split_plain_idx - seen
            left, right = tok[:cut], tok[cut:]
            if left:
                p1_parts.append(left)
            in_p2 = True
            if active_color_tag and 'FFFFFF' not in active_color_tag.upper():
                p2_parts.append(active_color_tag)
            if right:
                p2_parts.append(right)
            seen += len(tok)
    return ''.join(p1_parts).strip(), ''.join(p2_parts).strip()


def normalize_subs(subs: list, max_chars: float = 13.3) -> list:
    norm = []
    for st, ed, txt in subs:
        st, ed = float(st), float(ed)
        plain = strip_ass_tags(txt)
        if visual_len(plain) <= max_chars:
            norm.append((st, ed, txt))
        else:
            mid_idx = len(plain) // 2
            # Prefer splitting on punctuation/space near the middle to avoid breaking words
            best_idx = mid_idx
            for off in range(0, 4):
                for cand in (mid_idx + off, mid_idx - off):
                    if 2 <= cand <= len(plain) - 2 and plain[cand - 1] in '，。、！；： ,!?;':
                        best_idx = cand
                        break
                if best_idx != mid_idx:
                    break
            p1, p2 = _split_ass_preserving_tags(txt, best_idx)
            p1_plain = strip_ass_tags(p1)
            t_mid = round(st + (ed - st) * (len(p1_plain) / max(1, len(plain))), 2)
            norm.append((st, t_mid, p1))
            norm.append((t_mid, ed, p2))
    return norm


def render_applebar_pngs(subs: list, work_dir: str, prefix: str,
                         fontsize: int = 74, pad_x: int = 34, pad_y: int = 16,
                         radius: int = 28, bg_rgba=(18, 18, 22, 160),
                         border_rgba=(255, 255, 255, 48),
                         text_rgb=(255, 255, 255), hl_rgb=(255, 232, 0),
                         font_path: str = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts\SourceHanSansCN-Heavy.otf")):
    """Render each subtitle line as a crisp 2x-supersampled Apple-style rounded translucent pill PNG."""
    from PIL import Image, ImageDraw, ImageFont, ImageFilter
    if not os.path.exists(font_path):
        font_path = r'C:\Windows\Fonts\msyhbd.ttc'
    ss = 2
    font = ImageFont.truetype(font_path, fontsize * ss)
    # Parse ASS color tags {\c&H0000E6FF&} ... {\c&H00FFFFFF&} or 「...」
    tag_re = re.compile(r'(\{\\c&H[0-9A-Fa-f]+&\})')
    out_items = []
    for i, (st, ed, raw_txt) in enumerate(subs):
        segs = []
        if '「' in raw_txt and '」' in raw_txt:
            for part in re.split(r'(「[^」]+」)', raw_txt):
                if not part:
                    continue
                if part.startswith('「') and part.endswith('」'):
                    segs.append((part[1:-1], hl_rgb))
                else:
                    segs.append((part, text_rgb))
        else:
            cur_col = text_rgb
            for tok in tag_re.split(raw_txt):
                if not tok:
                    continue
                if tok.startswith('{\\c&H'):
                    cur_col = text_rgb if 'FFFFFF' in tok.upper() else hl_rgb
                else:
                    segs.append((tok, cur_col))
        if not segs:
            continue
        dummy = Image.new('RGBA', (10, 10))
        dd = ImageDraw.Draw(dummy)
        space_w = int(fontsize * ss * 0.42)
        # Split whitespace out of segments so fonts missing ASCII space glyph never draw tofu boxes
        flat_segs = []
        for s_txt, col in segs:
            for piece in re.split(r'(\s+)', s_txt):
                if piece:
                    flat_segs.append((piece, col))
        segs = flat_segs
        total_w = 0
        seg_widths = []
        for s_txt, _ in segs:
            if s_txt.isspace():
                w = space_w * len(s_txt)
                seg_widths.append((w, 0))
            else:
                bb = dd.textbbox((0, 0), s_txt, font=font)
                w = bb[2] - bb[0]
                seg_widths.append((w, bb[0]))
            total_w += w
        ref_bb = dd.textbbox((0, 0), '示例品牌礼盒26袋！', font=font)
        text_h = ref_bb[3] - ref_bb[1]
        box_w = total_w + pad_x * 2 * ss
        box_h = text_h + pad_y * 2 * ss
        sh_pad = 14 * ss
        canvas_w = box_w + sh_pad * 2
        canvas_h = box_h + sh_pad * 2
        img = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
        # Soft drop shadow
        sh = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
        sd = ImageDraw.Draw(sh)
        sd.rounded_rectangle(
            [sh_pad, sh_pad + 4 * ss, sh_pad + box_w, sh_pad + box_h + 4 * ss],
            radius=radius * ss, fill=(0, 0, 0, 68)
        )
        sh = sh.filter(ImageFilter.GaussianBlur(radius=6 * ss))
        img = Image.alpha_composite(img, sh)
        # Main translucent rounded pill + subtle Apple glass rim
        pill = Image.new('RGBA', (canvas_w, canvas_h), (0, 0, 0, 0))
        pd = ImageDraw.Draw(pill)
        pd.rounded_rectangle(
            [sh_pad, sh_pad, sh_pad + box_w, sh_pad + box_h],
            radius=radius * ss, fill=tuple(bg_rgba),
            outline=tuple(border_rgba), width=max(1, int(1.5 * ss))
        )
        img = Image.alpha_composite(img, pill)
        td = ImageDraw.Draw(img)
        cur_x = sh_pad + pad_x * ss
        cur_y = sh_pad + pad_y * ss - ref_bb[1]
        for (s_txt, col), (w, x_off) in zip(segs, seg_widths):
            if not s_txt.isspace():
                # Subtle text drop shadow for crispness on translucent bg
                td.text((cur_x - x_off, cur_y + 2 * ss), s_txt, font=font, fill=(0, 0, 0, 95))
                td.text((cur_x - x_off, cur_y), s_txt, font=font, fill=(*col, 255))
            cur_x += w
        final_w = canvas_w // ss
        final_h = canvas_h // ss
        img = img.resize((final_w, final_h), Image.LANCZOS)
        png_path = os.path.join(work_dir, f'_applebar_{prefix}_{i}.png')
        img.save(png_path, 'PNG')
        out_items.append((st, ed, png_path, final_w, final_h, sh_pad // ss))
    return out_items


def write_ass(subs: list, ass_path: str, fontsize: int = 76, margin_v: int = 405,
              style: str = 'top', bottom_margin: int = 320, line_step: int = 0,
              pad: int = 15, font: str = 'Source Han Sans CN Heavy', bold: int = -1,
              outline: float = 2.8, shadow: float = 1.4,
              uniform_fontsize: bool = True, sub_pop: bool = False,
              bar_align: str = 'bottom', top_margin: int = 220,
              bar_bg_color: str = '&H002A34E8', bar_text_color: str = '&H00FFFFFF'):
    """style='top'   : top-centered yellow-highlight captions with clean outline & true custom font.
       style='redbar': solid color bars + text (supports bottom/top anchor & custom bg/text colors).
    """
    punch_fs = round(fontsize * 1.15)
    if style == 'redbar':
        align_code = 8 if bar_align == 'top' else 2
        header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: RedBar,{font},{fontsize},{bar_text_color},&H000000FF,{bar_bg_color},&H00000000,{bold},0,0,0,100,100,1.2,0,3,{pad},0,{align_code},40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
        safe_subs = normalize_subs(subs, max_chars=13.0)
        step = line_step or int(round(fontsize * 1.65))
        n = len(safe_subs)
        with open(ass_path, 'w', encoding='utf-8-sig') as f:
            f.write(header)
            for i, (st, ed, txt) in enumerate(safe_subs):
                mv = (top_margin + i * step) if bar_align == 'top' else (bottom_margin + (n - 1 - i) * step)
                f.write(f'Dialogue: 0,{fmt_ass_ts(st)},{fmt_ass_ts(ed)},RedBar,,0,0,{mv},,{txt}\n')
        return

    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font},{fontsize},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,{bold},0,0,0,100,100,0,0,1,{outline},{shadow},8,32,32,{margin_v},1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    max_chars = 13.3 if fontsize >= 74 else 16.3
    safe_subs = normalize_subs(subs, max_chars=max_chars)
    with open(ass_path, 'w', encoding='utf-8-sig') as f:
        f.write(header)
        for st, ed, txt in safe_subs:
            prefix = ''
            plain_len = visual_len(strip_ass_tags(txt))
            if not uniform_fontsize and plain_len <= 6.0:
                prefix += f'{{\\fs{punch_fs}}}'
            if sub_pop:
                prefix += r'{\fscx93\fscy93\t(0,80,\fscx100\fscy100)}'
            f.write(f'Dialogue: 0,{fmt_ass_ts(st)},{fmt_ass_ts(ed)},Default,,0,0,0,,{prefix}{txt}\n')


def stabilize_pass1(src_path: str, ss: float, read_dur: float, trf_name: str, work_dir: str):
    """Run vidstabdetect pass 1 on trimmed clip range inside work_dir to avoid drive-letter colon issues."""
    cmd = [
        'ffmpeg', '-y', '-ss', f'{ss:.3f}', '-t', f'{read_dur:.3f}',
        '-i', src_path,
        '-vf', f'vidstabdetect=shakiness=5:accuracy=15:stepsize=6:result={trf_name}',
        '-f', 'null', '-'
    ]
    subprocess.run(cmd, check=True, capture_output=True, cwd=work_dir)


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec', required=True)
    ap.add_argument('--draft', action='store_true', help='Fast 360x640 @15fps lightweight proxy render (~2MB) for multimodal video review before final 1080p60 render')
    ap.add_argument('--skip_lint', action='store_true', help='Skip pre-render compliance & craft lint check')
    args = ap.parse_args()

    spec = json.load(open(args.spec, encoding='utf-8-sig'))
    if not args.skip_lint:
        lint_issues = lint_spec.lint_spec(spec, os.path.basename(args.spec))
        if lint_spec.report(lint_issues, os.path.basename(args.spec)) != 0:
            raise SystemExit('⛔ 渲染前合规/工艺体检未通过（详见上方 ❌ 项），已中止渲染！修改 job_spec 后重试，或调试时加 --skip_lint。')
    src_dir = spec['src_dir']
    durs = json.load(open(spec['durs_json'], encoding='utf-8-sig'))
    audio_wav = spec.get('audio_wav') or ''
    bgm = spec.get('bgm') or ''
    bgm_vol = float(spec.get('bgm_vol', spec.get('bgm_volume', 0.22)))
    voice_enhance = bool(spec.get('voice_enhance', True))
    maxrate = str(spec.get('maxrate', '16M'))
    total_dur = float(spec['total_dur'])
    out_mp4 = spec['out_mp4']
    audit_jpg = spec['audit_jpg']
    variant = spec.get('variant', 'A')
    target_fps = 15 if args.draft else int(spec.get('fps', 60))
    encoder_choice = spec.get('encoder', 'nvenc').lower()
    crf = 30 if args.draft else int(spec.get('crf', 21))
    if args.draft:
        maxrate = '1500k'
        out_mp4 = os.path.join(os.path.dirname(audit_jpg), os.path.splitext(os.path.basename(out_mp4))[0] + '_draft.mp4')
    keep_temp = bool(spec.get('keep_temp', False))

    fontsize = int(spec.get('fontsize', 76))
    uniform_fontsize = bool(spec.get('uniform_fontsize', True))
    sub_pop = bool(spec.get('sub_pop', False))
    sub_outline = float(spec.get('sub_outline', 2.8))
    sub_shadow = float(spec.get('sub_shadow', 1.4))
    margin_v = int(spec.get('margin_v', 405))
    sub_style = spec.get('sub_style', 'top')
    sub_bottom = int(spec.get('sub_bottom_margin', 320))
    sub_bar_align = spec.get('sub_bar_align', 'bottom')
    sub_top_margin = int(spec.get('sub_top_margin', 220))
    sub_bg_color = spec.get('sub_bg_color', '&H002A34E8')
    sub_text_color = spec.get('sub_text_color', '&H00FFFFFF')
    sub_step = int(spec.get('sub_line_step', 0))
    sub_pad = int(spec.get('sub_pad', 15))
    sub_font = spec.get('font', 'Source Han Sans CN Heavy')
    sub_bold = int(spec.get('font_bold', -1))
    anti_dup = spec.get('anti_dup') or {}
    if anti_dup is True:
        anti_dup = {'pitch_semitones': 0.25, 'grain': 3}

    shots = spec['shots']
    subs = spec['subs']

    os.makedirs(os.path.dirname(out_mp4), exist_ok=True)
    work_dir = os.path.dirname(audit_jpg)
    os.makedirs(work_dir, exist_ok=True)

    temp_files = []

    ass_path = os.path.join(work_dir, f'subs_{os.path.basename(out_mp4)}.ass')
    write_ass(subs, ass_path, fontsize=fontsize, margin_v=margin_v,
              style=sub_style, bottom_margin=sub_bottom, line_step=sub_step, pad=sub_pad,
              font=sub_font, bold=sub_bold, outline=sub_outline, shadow=sub_shadow,
              uniform_fontsize=uniform_fontsize, sub_pop=sub_pop,
              bar_align=sub_bar_align, top_margin=sub_top_margin,
              bar_bg_color=sub_bg_color, bar_text_color=sub_text_color)

    n = len(shots)
    dur_sum = sum(float(s['dur']) for s in shots)
    diff = total_dur - dur_sum
    if abs(diff) > 0.35:
        raise ValueError(f'Shot dur sum {dur_sum:.3f}s differs from total_dur {total_dur:.3f}s by {diff:+.3f}s (>0.35s).')
    if abs(diff) > 1e-4:
        shots[-1]['dur'] = round(float(shots[-1]['dur']) + diff, 4)

    trim_durs = [float(s['dur']) for s in shots]
    for i in range(1, n):
        xf = float(shots[i].get('xfade', 0.0))
        if xf > 0:
            trim_durs[i - 1] += xf

    inputs, fc = [], []
    inp_idx = 0
    for i, s in enumerate(shots):
        td = trim_durs[i]
        split_h = s.get('split_h')

        if split_h:
            # Side-by-side high-conversion split screen (538 + 4px white divider + 538 = 1080x1920)
            l_fn = s['file']
            l_ss = float(s['ss'])
            l_spd = max(0.2, min(5.0, float(s.get('speed', 1.0))))
            l_cx = max(0, min(140, int(s.get('crop_x', 70))))
            l_cy = max(0, min(248, int(s.get('crop_y', 60))))
            l_zoom = max(1.0, min(1.5, float(s.get('zoom', 1.0))))
            l_desat = s.get('left_desat', s.get('desat'))
            l_read = td * l_spd

            r_fn = split_h['file']
            r_ss = float(split_h['ss'])
            r_spd = max(0.2, min(5.0, float(split_h.get('speed', 1.0))))
            r_cx = max(0, min(140, int(split_h.get('crop_x', 70))))
            r_cy = max(0, min(248, int(split_h.get('crop_y', 60))))
            r_zoom = max(1.0, min(1.5, float(split_h.get('zoom', 1.0))))
            r_desat = split_h.get('desat')
            r_read = td * r_spd

            assert l_fn in durs, f'File {l_fn} not found in durs.json'
            assert r_fn in durs, f'File {r_fn} not found in durs.json'
            assert l_ss + l_read <= durs[l_fn] - 0.05, f'Shot #{i+1} left ({l_fn}) exceeds duration'
            assert r_ss + r_read <= durs[r_fn] - 0.05, f'Shot #{i+1} right ({r_fn}) exceeds duration'

            l_full, l_is_sdr = resolve_sdr_proxy(src_dir, l_fn)
            r_full, r_is_sdr = resolve_sdr_proxy(src_dir, r_fn)
            l_idx = inp_idx
            inputs.extend(['-ss', f'{l_ss:.3f}', '-t', f'{l_read:.3f}', '-i', l_full])
            inp_idx += 1
            r_idx = inp_idx
            inputs.extend(['-ss', f'{r_ss:.3f}', '-t', f'{r_read:.3f}', '-i', r_full])
            inp_idx += 1

            def _half_chain(idx_in, full_p, is_sdr, spd, cx_v, cy_v, zm_v, ds_v, pad_div):
                cp_h = color_prefix(full_p, is_sdr_proxy=is_sdr)
                ds_f = f'eq=saturation={float(ds_v):.2f}:brightness=-0.02,' if ds_v is not None else ''
                sp_f = f'setpts=(PTS-STARTPTS)/{spd:.4f},' if abs(spd - 1.0) > 0.001 else 'setpts=PTS-STARTPTS,'
                th = int(round(1920 * zm_v / 2) * 2)
                tw = max(538, int(round(538 * zm_v / 2) * 2))
                dx = int(round((cx_v - 70) * 3.0))
                dy = int(round((cy_v - 100) * 2.0))
                pad_f = ',pad=542:1920:0:0:white' if pad_div else ''
                return (
                    f"[{idx_in}:v]{cp_h}{ds_f}{sp_f}fps={target_fps},settb=AVTB,"
                    f"scale={tw}:{th}:force_original_aspect_ratio=increase:flags=lanczos,"
                    f"crop=538:1920:'max(0,min(iw-538,(iw-538)/2+({dx})))':'max(0,min(ih-1920,(ih-1920)/2+({dy})))'"
                    f"{pad_f},trim=duration={td:.4f},setpts=PTS-STARTPTS,setsar=1,format=yuv420p"
                )

            fc.append(_half_chain(l_idx, l_full, l_is_sdr, l_spd, l_cx, l_cy, l_zoom, l_desat, True) + f'[v{i}_L]')
            fc.append(_half_chain(r_idx, r_full, r_is_sdr, r_spd, r_cx, r_cy, r_zoom, r_desat, False) + f'[v{i}_R]')
            fc.append(f'[v{i}_L][v{i}_R]hstack=inputs=2,settb=AVTB,setsar=1,format=yuv420p[v{i}]')
            continue

        fn = s['file']
        ss = float(s['ss'])
        freeze_end = max(0.0, min(td - 0.15, float(s.get('freeze_end', 0.0))))
        play_out = td - freeze_end
        speed_ramp = s.get('speed_ramp')

        if speed_ramp and isinstance(speed_ramp, list):
            raw_durs = [max(0.05, float(seg['dur'])) for seg in speed_ramp]
            scale_k = play_out / sum(raw_durs)
            ramp_segs = []
            src_read_dur = 0.0
            for seg, rd in zip(speed_ramp, raw_durs):
                seg_out = rd * scale_k
                seg_spd = max(0.2, min(5.0, float(seg.get('speed', 1.0))))
                seg_src = seg_out * seg_spd
                ramp_segs.append((src_read_dur, seg_src, seg_out, seg_spd))
                src_read_dur += seg_src
            speed = 1.0
        else:
            ramp_segs = None
            speed = max(0.2, min(5.0, float(s.get('speed', 1.0))))
            src_read_dur = play_out * speed

        cx = max(0, min(140, int(s.get('crop_x', 70))))
        cy = max(0, min(248, int(s.get('crop_y', 100))))
        zoom = max(1.0, min(1.5, float(s.get('zoom', 1.0))))
        motion = str(s.get('motion', '') or ('push' if s.get('push', False) else 'none')).lower()
        stab = bool(s.get('stabilize', False))
        hflip = bool(s.get('hflip', False))
        desat = s.get('desat')

        assert fn in durs, f'File {fn} not found in durs.json'
        assert ss + src_read_dur <= durs[fn] - 0.05, (
            f'Shot #{i+1} ({fn}): ss({ss:.2f}) + read_dur({src_read_dur:.2f}) = {ss+src_read_dur:.2f}s > safe {durs[fn]-0.05:.2f}s'
        )

        full_src, is_sdr = resolve_sdr_proxy(src_dir, fn)
        cur_in = inp_idx
        inputs.extend(['-ss', f'{ss:.3f}', '-t', f'{src_read_dur:.3f}', '-i', full_src])
        inp_idx += 1

        stab_filter = ''
        if stab:
            trf_name = f'_stab_{i}_{os.path.basename(out_mp4)}.trf'
            try:
                stabilize_pass1(full_src, ss, src_read_dur, trf_name, work_dir)
                stab_filter = f"vidstabtransform=input={trf_name}:smoothing=10:zoom=3:interpol=bicubic,"
                temp_files.append(os.path.join(work_dir, trf_name))
            except Exception as e:
                print(f"Warning: Stabilization pass 1 failed for shot #{i+1} ({e}), skipping stabilization.")

        sw = int(round(1220 * zoom / 2) * 2)
        sh = int(round(2168 * zoom / 2) * 2)
        fx = max(0, min(sw - 1080, int(round((cx + 540) * zoom - 540))))
        fy = max(0, min(sh - 1920, int(round((cy + 960) * zoom - 960))))

        base_fit = f'scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,crop={sw}:{sh}:(iw-{sw})/2:(ih-{sh})/2'
        # Pre-scale 4K inputs BEFORE slow 32-bit float CPU zscale/tonemap (zero quality loss at 1080p; skipped if already SDR mezzanine)
        if args.draft:
            pre_scale = "scale='min(iw,480)':-2:flags=fast_bilinear,"
        elif is_sdr:
            pre_scale = ""
        else:
            pre_w = 1440 if motion in ('push', 'pull', 'crash_zoom') else max(1220, sw)
            pre_scale = f"scale='min(iw,{pre_w})':-2:flags=lanczos,"
        cp = pre_scale + color_prefix(full_src, is_sdr_proxy=is_sdr)
        desat_f = f'eq=saturation={float(desat):.2f}:brightness=-0.02,' if desat is not None else ''
        cf_val = s.get('color_filter')
        cf_f = (cf_val.rstrip(',') + ',') if cf_val else ''
        desat_f = desat_f + cf_f
        flip_f = 'hflip,' if hflip else ''
        freeze_f = f'tpad=stop_mode=clone:stop_duration={freeze_end:.3f},' if freeze_end > 0.001 else ''

        # Stage 1: temporal shaping (color, stabilize, desat, speed or speed_ramp, optional end freeze) -> [v{i}_t]
        if ramp_segs:
            k_segs = len(ramp_segs)
            fc.append(f'[{cur_in}:v]{cp}{stab_filter}{desat_f}setpts=PTS-STARTPTS,split={k_segs}' + ''.join(f'[v{i}_rs{k}]' for k in range(k_segs)))
            p_labels = []
            for k, (src_st, seg_src, _seg_out, seg_spd) in enumerate(ramp_segs):
                fc.append(
                    f'[v{i}_rs{k}]trim=start={src_st:.4f}:duration={seg_src:.4f},'
                    f'setpts=(PTS-STARTPTS)/{seg_spd:.4f},fps={target_fps},settb=AVTB[v{i}_rp{k}]'
                )
                p_labels.append(f'[v{i}_rp{k}]')
            fc.append(
                ''.join(p_labels) +
                f'concat=n={k_segs}:v=1:a=0,{freeze_f}fps={target_fps},trim=duration={td:.4f},setpts=PTS-STARTPTS,settb=AVTB[v{i}_t]'
            )
            t_in = f'v{i}_t'
        else:
            speed_pts = f"setpts=(PTS-STARTPTS)/{speed:.4f}," if abs(speed - 1.0) > 0.001 else "setpts=PTS-STARTPTS,"
            fc.append(
                f'[{cur_in}:v]{cp}{stab_filter}{desat_f}{speed_pts}{freeze_f}'
                f'fps={target_fps},trim=duration={td:.4f},setpts=PTS-STARTPTS,settb=AVTB[v{i}_t]'
            )
            t_in = f'v{i}_t'

        # Stage 2: spatial motion (push / pull / crash_zoom / pan_left / pan_right / static) -> [v{i}]
        frames = max(1, int(round(td * target_fps)))
        if motion in ('push', 'pull', 'crash_zoom'):
            if motion == 'push':
                z_expr = f"1+0.06*(3*pow(min(1,in/{frames}),2)-2*pow(min(1,in/{frames}),3))"
            elif motion == 'pull':
                z_expr = f"1.08-0.08*(3*pow(min(1,in/{frames}),2)-2*pow(min(1,in/{frames}),3))"
            else:
                zf = max(8, min(frames, int(round(0.35 * target_fps))))
                rem = max(1, frames - zf)
                z_expr = f"if(lte(in,{zf}),1+0.12*(1-pow(1-in/{zf},3)),1.12+0.03*min(1,(in-{zf})/{rem}))"
            zp_w, zp_h = (480, 854) if args.draft else (1440, 2560)
            zp_flags = 'fast_bilinear' if args.draft else 'lanczos'
            fc.append(
                f"[{t_in}]scale={zp_w}:{zp_h}:force_original_aspect_ratio=increase:flags={zp_flags},"
                f"crop={zp_w}:{zp_h}:(iw-{zp_w})/2:(ih-{zp_h})/2,"
                f"zoompan=z='{z_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=1:s={sw}x{sh}:fps={target_fps},"
                f"settb=AVTB,crop=1080:1920:{fx}:{fy},{flip_f}setsar=1,format=yuv420p[v{i}]"
            )
        elif motion in ('pan_left', 'pan_right'):
            if motion == 'pan_right':
                x_expr = f"(iw-1080)*(3*pow(min(1,t/{td:.4f}),2)-2*pow(min(1,t/{td:.4f}),3))"
            else:
                x_expr = f"(iw-1080)*(1-(3*pow(min(1,t/{td:.4f}),2)-2*pow(min(1,t/{td:.4f}),3)))"
            fc.append(
                f"[{t_in}]{base_fit},crop=1080:1920:'{x_expr}':{fy},{flip_f}settb=AVTB,setsar=1,format=yuv420p[v{i}]"
            )
        else:
            fc.append(
                f'[{t_in}]{base_fit},crop=1080:1920:{fx}:{fy},{flip_f}settb=AVTB,setsar=1,format=yuv420p[v{i}]'
            )

    cur_label, cur_len = 'v0', trim_durs[0]
    for i in range(1, n):
        xf = float(shots[i].get('xfade', 0.0))
        xf_type = str(shots[i].get('xfade_type', 'fade') or 'fade')
        out_label = f'm{i}'
        if xf > 0:
            fc.append(f'[{cur_label}][v{i}]xfade=transition={xf_type}:duration={xf:.2f}:offset={cur_len-xf:.3f},settb=AVTB[{out_label}]')
            cur_len = cur_len + trim_durs[i] - xf
        else:
            fc.append(f'[{cur_label}][v{i}]concat=n=2:v=1:a=0,settb=AVTB[{out_label}]')
            cur_len += trim_durs[i]
        cur_label = out_label

    col = resolve_color_preset(variant)
    grain = int(anti_dup.get('grain', 0)) if isinstance(anti_dup, dict) else 0
    grain_f = f',noise=alls={grain}:allf=t' if grain > 0 else ''
    fc.append(f'[{cur_label}]{col}{grain_f},trim=duration={total_dur:.3f},setpts=PTS-STARTPTS[v_graded]')

    # Optional subtitle-free clean cover frame export directly from [v_graded]
    cover_time = spec.get('cover_time')
    clean_cover_jpg = ''
    if cover_time is not None and not args.draft:
        ct = max(0.0, min(total_dur - 0.05, float(cover_time)))
        clean_cover_jpg = os.path.splitext(out_mp4)[0] + '_clean_frame.jpg'
        fc.append('[v_graded]split=2[v_main][v_cov_src]')
        fc.append(f"[v_cov_src]select='gte(t,{ct:.3f})',setpts=PTS-STARTPTS[vcov]")
        cur_v = 'v_main'
    else:
        cur_v = 'v_graded'

    idx = inp_idx

    # Optional PIP rounded popup cards (damped spring pop-in + clean safe-zone placement)
    popups = spec.get('popups', [])
    for p_idx, pop in enumerate(popups):
        p_img = pop.get('img', '')
        if not os.path.isabs(p_img):
            p_img = os.path.join(src_dir, p_img)
        if not os.path.exists(p_img):
            raise FileNotFoundError(f'Popup image missing: {p_img}')
        p_start = float(pop.get('start', 0.0))
        p_dur = float(pop.get('dur', 1.0))
        p_w = int(pop.get('width', 740))
        p_max_h = int(pop.get('max_h', 840))
        p_crop = pop.get('crop')
        pop_png, pw, ph = prep_popup_card(
            p_img, work_dir, p_idx, target_w=p_w, max_h=p_max_h, crop_box=p_crop
        )
        temp_files.append(pop_png)
        p_x = int(pop.get('x', (1080 - pw) // 2))
        p_y = int(pop.get('y', max(475, min(1420 - ph, 520))))
        inputs.extend(['-loop', '1', '-t', f'{p_dur:.3f}', '-r', str(target_fps), '-i', pop_png])
        fade_out_st = max(0.08, p_dur - 0.09)
        fc.append(
            f"[{idx}:v]format=rgba,"
            f"fade=t=in:st=0:d=0.07:alpha=1,"
            f"fade=t=out:st={fade_out_st:.3f}:d=0.09:alpha=1,"
            f"setpts=PTS+{p_start:.3f}/TB[pop_{p_idx}]"
        )
        y_expr = f"{p_y}+95*exp(-30*(t-{p_start:.3f}))*cos(24*(t-{p_start:.3f}))"
        fc.append(
            f"[{cur_v}][pop_{p_idx}]overlay=x={p_x}:y='{y_expr}':eof_action=pass:"
            f"enable='between(t,{p_start:.3f},{p_start + p_dur:.3f})'[v_pop_{p_idx}]"
        )
        cur_v = f'v_pop_{p_idx}'
        idx += 1

    # Optional live-room CTA arrow overlay (only when explicitly requested in spec)
    live_arrow = spec.get('live_arrow')
    if live_arrow:
        arrows = live_arrow if isinstance(live_arrow, list) else [live_arrow]
        for a_idx, arr in enumerate(arrows):
            a_st = float(arr.get('start', 1.0))
            a_ed = float(arr.get('end', total_dur))
            a_dur = max(0.2, a_ed - a_st)
            a_w = int(arr.get('width', 175))
            a_ang = float(arr.get('angle', 0.0))
            a_x = int(arr.get('x', 730))
            a_y = int(arr.get('y', 890))
            a_bounce = float(arr.get('bounce', 18.0))
            a_png, _, _ = generate_default_arrow_png(work_dir, target_w=a_w, angle=a_ang)
            temp_files.append(a_png)
            inputs.extend(['-loop', '1', '-t', f'{a_dur:.3f}', '-r', str(target_fps), '-i', a_png])
            fc.append(
                f"[{idx}:v]format=rgba,"
                f"fade=t=in:st=0:d=0.12:alpha=1,"
                f"setpts=PTS+{a_st:.3f}/TB[arr_{a_idx}]"
            )
            rad = math.radians(a_ang)
            dx = a_bounce * math.cos(rad)
            dy = a_bounce * math.sin(rad)
            x_expr = f"{a_x}+{dx:.2f}*abs(sin(4*(t-{a_st:.3f})))" if abs(dx) > 0.1 else f"{a_x}"
            y_expr = f"{a_y}+{dy:.2f}*abs(sin(4*(t-{a_st:.3f})))" if abs(dy) > 0.1 else f"{a_y}"
            fc.append(
                f"[{cur_v}][arr_{a_idx}]overlay=x='{x_expr}':y='{y_expr}':eof_action=pass:"
                f"enable='between(t,{a_st:.3f},{a_ed:.3f})'[v_arr_{a_idx}]"
            )
            cur_v = f'v_arr_{a_idx}'
            idx += 1

    # Compliance rule: No promotional stickers/badges or CTA arrows allowed on screen (Douyin compliance).
    if sub_style == 'applebar':
        ab_pad_x = int(spec.get('apple_pad_x', 34))
        ab_pad_y = int(spec.get('apple_pad_y', 16))
        ab_radius = int(spec.get('apple_radius', 28))
        ab_bg = tuple(spec.get('apple_bg_rgba', [18, 18, 22, 158]))
        ab_border = tuple(spec.get('apple_border_rgba', [255, 255, 255, 48]))
        ab_font_path = spec.get('apple_font_path', os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\Windows\Fonts\SourceHanSansCN-Heavy.otf"))
        ab_items = render_applebar_pngs(
            subs, work_dir, os.path.splitext(os.path.basename(out_mp4))[0],
            fontsize=fontsize, pad_x=ab_pad_x, pad_y=ab_pad_y, radius=ab_radius,
            bg_rgba=ab_bg, border_rgba=ab_border, font_path=ab_font_path,
        )
        ab_step = sub_step or int(round(fontsize * 1.62))
        for b_idx, (st, ed, b_png, b_w, b_h, b_sh) in enumerate(ab_items):
            temp_files.append(b_png)
            inputs.extend(['-loop', '1', '-i', b_png])
            bx = (1080 - b_w) // 2
            by = sub_top_margin + b_idx * ab_step - b_sh
            fc.append(f"[{idx}:v]format=rgba[ab_{b_idx}]")
            fc.append(
                f"[{cur_v}][ab_{b_idx}]overlay=x={bx}:y={by}:eof_action=pass:"
                f"enable='between(t,{st:.3f},{ed:.3f})'[v_ab_{b_idx}]"
            )
            cur_v = f'v_ab_{b_idx}'
            idx += 1
        fc.append(f"[{cur_v}]trim=duration={total_dur:.3f},setpts=PTS-STARTPTS[vout]")
    else:
        ass_esc = ass_path.replace('\\', '/').replace(':', '\\:')
        fc.append(f"[{cur_v}]ass='{ass_esc}',trim=duration={total_dur:.3f},setpts=PTS-STARTPTS[vout]")

    # Audio chain: Broadcast Voice (-14 LUFS) + optional BGM Sidechain Ducking + optional anti_dup pitch shift
    pitch_st = float(anti_dup.get('pitch_semitones', 0.0)) if isinstance(anti_dup, dict) else 0.0
    pitch_f = ''
    if abs(pitch_st) > 1e-3:
        ratio = 2.0 ** (pitch_st / 12.0)
        pitch_f = f'asetrate=44100*{ratio:.6f},aresample=44100,atempo={1.0/ratio:.6f},'

    vo_chain = (
        'highpass=f=85,acompressor=threshold=-18dB:ratio=2.5:attack=10:release=120,'
        if voice_enhance else ''
    ) + pitch_f + 'loudnorm=I=-14:TP=-1.0:LRA=7'

    # Compliance & Pure Voiceover rule: When audio_wav (voiceover) is provided, NEVER mix BGM.
    if audio_wav:
        inputs.extend(['-i', audio_wav])
        fc.append(f'[{idx}:a]aformat=sample_rates=44100:channel_layouts=stereo,{vo_chain},atrim=0:{total_dur:.3f},apad=whole_dur={total_dur:.3f}[aout]')
    elif bgm:
        inputs.extend(['-stream_loop', '-1', '-i', bgm])
        fc.append(
            f'[{idx}:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS,'
            f'loudnorm=I=-15:TP=-1.5:LRA=11,'
            f'afade=t=in:st=0:d=0.30,'
            f'afade=t=out:st={max(0.1, total_dur - 1.0):.2f}:d=1.0[aout]'
        )
    else:
        inputs.extend(['-f', 'lavfi', '-i', 'anullsrc=r=44100:cl=stereo'])
        fc.append(f'[{idx}:a]atrim=0:{total_dur:.3f},asetpts=PTS-STARTPTS[aout]')

    if args.draft:
        fc.append('[vout]scale=360:640:flags=bilinear[vdraft]')
    vmap = '[vdraft]' if args.draft else '[vout]'

    def build_cmd(use_nvenc: bool):
        rate_args = ['-maxrate', maxrate, '-bufsize', '3M' if args.draft else '32M'] if maxrate else []
        if use_nvenc:
            preset = 'p1' if args.draft else 'p5'
            aq_args = [] if args.draft else ['-spatial-aq', '1', '-temporal-aq', '1', '-rc-lookahead', '20', '-bf', '3']
            enc_args = ['-c:v', 'h264_nvenc', '-preset', preset, '-cq', str(crf), '-rc:v', 'vbr', '-b:v', '0', *aq_args, *rate_args]
        else:
            preset = 'veryfast' if args.draft else 'medium'
            enc_args = ['-c:v', 'libx264', '-preset', preset, '-crf', str(crf), *rate_args]

        a_args = ['-c:a', 'aac', '-b:a', '48k', '-ac', '1', '-ar', '44100'] if args.draft else ['-c:a', 'aac', '-b:a', '192k', '-ar', '44100']
        cmd = [
            'ffmpeg', '-y', *inputs, '-filter_complex', ';'.join(fc),
            '-map', vmap, '-map', '[aout]', '-t', f'{total_dur:.3f}',
            *enc_args,
            '-pix_fmt', 'yuv420p', '-color_range', 'tv',
            '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
            '-profile:v', 'high', '-level:v', '4.2',
            *a_args, '-movflags', '+faststart', out_mp4
        ]
        if clean_cover_jpg and not args.draft:
            cmd.extend(['-map', '[vcov]', '-frames:v', '1', '-q:v', '2', '-update', '1', clean_cover_jpg])
        return cmd

    use_gpu = (encoder_choice == 'nvenc')
    cmd = build_cmd(use_gpu)
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=work_dir)

    if proc.returncode != 0 and use_gpu:
        print("NVENC failed, attempting fallback to CPU libx264...")
        cmd = build_cmd(False)
        proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace', cwd=work_dir)

    if proc.returncode != 0:
        dbg = os.path.join(work_dir, 'render_last_error.log')
        with open(dbg, 'w', encoding='utf-8') as fp:
            fp.write(' '.join(cmd) + '\n\n' + proc.stderr)
        raise RuntimeError(f'FFmpeg failed (full log -> {dbg}):\n{proc.stderr[-1500:]}')

    # Verification
    info = json.loads(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,profile,pix_fmt,width,height,duration,r_frame_rate', '-of', 'json', out_mp4],
        text=True
    ))
    v_s = next(s for s in info['streams'] if s['codec_type'] == 'video')
    a_s = next(s for s in info['streams'] if s['codec_type'] == 'audio')
    exp_w, exp_h = (360, 640) if args.draft else (1080, 1920)
    assert v_s['pix_fmt'] == 'yuv420p' and v_s['width'] == exp_w and v_s['height'] == exp_h
    assert abs(float(v_s['duration']) - float(a_s['duration'])) < 0.08
    fps_num, fps_den = map(float, v_s['r_frame_rate'].split('/'))
    fps_eval = fps_num / max(1.0, fps_den)
    tag = 'DRAFT PROXY' if args.draft else 'VERIFIED'
    sz_mb = os.path.getsize(out_mp4) / 1024 / 1024
    print(f"{tag} {os.path.basename(out_mp4)} ({sz_mb:.2f}MB): {v_s['width']}x{v_s['height']} @{fps_eval:.0f}fps {v_s['profile']} {v_s['pix_fmt']} | v={float(v_s['duration']):.3f}s a={float(a_s['duration']):.3f}s")
    if args.draft:
        return
    if clean_cover_jpg and os.path.exists(clean_cover_jpg):
        print(f"CLEAN COVER FRAME (no subtitles) -> {clean_cover_jpg}")

    # Generate 2fps audit sheet
    fdir = os.path.join(work_dir, '_audit_frames_' + os.path.splitext(os.path.basename(out_mp4))[0])
    os.makedirs(fdir, exist_ok=True)
    for old in os.listdir(fdir):
        os.remove(os.path.join(fdir, old))
    subprocess.run(['ffmpeg', '-y', '-i', out_mp4, '-vf', 'fps=2,scale=216:-1', os.path.join(fdir, 'f_%03d.jpg')], check=True, capture_output=True)
    imgs = [Image.open(os.path.join(fdir, f)) for f in sorted(os.listdir(fdir)) if f.endswith('.jpg')]
    cols, w, h = 8, imgs[0].size[0], imgs[0].size[1]
    rows = (len(imgs) + cols - 1) // cols
    sheet = Image.new('RGB', (cols * w, rows * h), (15, 15, 15))
    for i_im, im in enumerate(imgs):
        sheet.paste(im, ((i_im % cols) * w, (i_im // cols) * h))
        im.close()
    sheet.save(audit_jpg, quality=88)
    print(f'AUDIT SHEET ({len(imgs)} frames @2fps) -> {audit_jpg}')

    # Auto-cleanup temporary files to keep _work_cut clean
    if not keep_temp:
        shutil.rmtree(fdir, ignore_errors=True)
        for tf in temp_files:
            try:
                if os.path.exists(tf):
                    os.remove(tf)
            except Exception:
                pass


if __name__ == '__main__':
    main()
