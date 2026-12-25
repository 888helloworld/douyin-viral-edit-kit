"""Compact QA for rendered Douyin shorts — one line per file, cheap contact sheet,
plus optional Douyin UI safe-zone overlay and black-frame / long-silence anomaly detection.

Usage:
  python qa_summary.py --input "E:/.../成片.mp4" --safe_zone --check_anomalies
  python qa_summary.py --input_dir "E:/.../成片" --sheet_dir "E:/.../_work_cut/qa" --safe_zone
"""
import argparse, json, os, re, subprocess
from PIL import Image, ImageDraw

FIELDS = ('format=duration,bit_rate:stream=codec_type,codec_name,width,height,pix_fmt,'
          'color_space,color_transfer,color_primaries,color_range,r_frame_rate,'
          'sample_rate,channels,duration,bit_rate')


def probe(path: str) -> dict:
    out = subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_entries', FIELDS, '-of', 'json', path],
        text=True, encoding='utf-8', errors='replace')
    d = json.loads(out)
    v = next(s for s in d['streams'] if s['codec_type'] == 'video')
    a = next((s for s in d['streams'] if s['codec_type'] == 'audio'), {})
    return {
        'file': os.path.basename(path),
        'dur': round(float(d['format']['duration']), 3),
        'v': round(float(v.get('duration') or 0), 3),
        'a': round(float(a.get('duration') or 0), 3),
        'wh': f"{v.get('width')}x{v.get('height')}",
        'pix': v.get('pix_fmt', ''),
        'space': f"{v.get('color_space', '?')}/{v.get('color_transfer', '?')}",
        'fps': v.get('r_frame_rate', ''),
        'kbps': round(float(d['format'].get('bit_rate') or 0) / 1000),
        'acodec': f"{a.get('codec_name', '-')}/{a.get('sample_rate', '-')}",
    }


def detect_anomalies(path: str) -> list:
    """Detect accidental black frames (>=0.1s) or dead silence gaps (>=0.65s)."""
    flags = []
    proc = subprocess.run(
        ['ffmpeg', '-i', path,
         '-vf', 'blackdetect=d=0.10:pix_th=0.10',
         '-af', 'silencedetect=noise=-40dB:d=0.65',
         '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace'
    )
    blacks = re.findall(r'black_duration:([0-9.]+)', proc.stderr)
    silences = re.findall(r'silence_duration:\s*([0-9.]+)', proc.stderr)
    if blacks:
        flags.append(f'BLACK({len(blacks)})')
    if silences:
        flags.append(f'SILENCE({len(silences)}>{max(map(float, silences)):.1f}s)')
    return flags


def draw_safe_zone_grid(sheet_path: str, cols: int = 10, rows: int = 6, pad: int = 2, margin: int = 2):
    """Overlay subtle Douyin UI safe-zone guides on each tile of the contact sheet.
    Top ~11% (search/status), Right ~16% (like/avatar), Bottom ~24% (caption + yellow cart).
    """
    im = Image.open(sheet_path).convert('RGBA')
    ov = Image.new('RGBA', im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(ov)

    tile_w = (im.width - 2 * margin - (cols - 1) * pad) / cols
    tile_h = (im.height - 2 * margin - (rows - 1) * pad) / rows

    for r in range(rows):
        for c in range(cols):
            x0 = int(round(margin + c * (tile_w + pad)))
            y0 = int(round(margin + r * (tile_h + pad)))
            x1 = int(round(x0 + tile_w))
            y1 = int(round(y0 + tile_h))
            # Safe box: left=4%, right=84%, top=11%, bottom=76%
            sx0 = int(round(x0 + tile_w * 0.04))
            sx1 = int(round(x0 + tile_w * 0.84))
            sy0 = int(round(y0 + tile_h * 0.11))
            sy1 = int(round(y0 + tile_h * 0.76))
            d.rectangle((sx0, sy0, sx1, sy1), outline=(0, 255, 180, 110), width=1)

    Image.alpha_composite(im, ov).convert('RGB').save(sheet_path, quality=88)


def sheet(path: str, dst: str, fps: float = 1.0, width: int = 140, safe_zone: bool = False) -> str:
    """Cheap 1fps contact sheet; big enough to spot framing/action, not to read text."""
    subprocess.run(
        ['ffmpeg', '-v', 'error', '-y', '-i', path, '-vf',
         f'fps={fps},scale={width}:-2,tile=10x6:padding=2:margin=2',
         '-frames:v', '1', '-q:v', '4', dst], check=True, capture_output=True)
    if safe_zone and os.path.exists(dst):
        draw_safe_zone_grid(dst, cols=10, rows=6, pad=2, margin=2)
    return dst


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', nargs='*', default=[])
    ap.add_argument('--input_dir', default=None)
    ap.add_argument('--sheet_dir', default=None)
    ap.add_argument('--safe_zone', action='store_true', help='Overlay Douyin UI safe-zone guides on contact sheet')
    ap.add_argument('--check_anomalies', action='store_true', help='Check for accidental black frames or >0.65s dead silence')
    ap.add_argument('--json', action='store_true')
    args = ap.parse_args()

    paths = list(args.input)
    if args.input_dir:
        paths += [os.path.join(args.input_dir, f) for f in sorted(os.listdir(args.input_dir))
                  if f.lower().endswith('.mp4')]
    if not paths:
        ap.error('give --input or --input_dir')

    rows = []
    for p in paths:
        r = probe(p)
        ok = (r['pix'] == 'yuv420p' and r['wh'] == '1080x1920'
              and abs(r['v'] - r['a']) < 0.05 and r['space'].startswith('bt709'))
        anomalies = detect_anomalies(p) if args.check_anomalies else []
        if anomalies:
            r['ok'] = 'WARN:' + ','.join(anomalies)
        else:
            r['ok'] = 'PASS' if ok else 'CHECK'
        rows.append(r)
        if args.sheet_dir:
            os.makedirs(args.sheet_dir, exist_ok=True)
            dst = os.path.join(args.sheet_dir, os.path.splitext(r['file'])[0] + '_1fps.jpg')
            r['sheet'] = sheet(p, dst, safe_zone=args.safe_zone)

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=1))
        return

    print(f"{'file':38} {'v/a/fmt':>20} {'size':>10} {'pix':>8} {'space':>18} "
          f"{'fps':>6} {'kbps':>6} {'audio':>12}  chk")
    for r in rows:
        print(f"{r['file'][:38]:38} {r['v']:6.3f}/{r['a']:6.3f}/{r['dur']:6.3f} "
              f"{r['wh']:>10} {r['pix']:>8} {r['space']:>18} {r['fps']:>6} "
              f"{r['kbps']:>6} {r['acodec']:>12}  {r['ok']}")


if __name__ == '__main__':
    main()
