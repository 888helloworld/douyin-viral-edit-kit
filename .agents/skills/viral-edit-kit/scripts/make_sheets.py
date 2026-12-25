"""Compact contact-sheet generator for a new batch: 1-2 frames per clip, big labels.
Usage: python make_sheets.py --src_dir DIR --out_dir DIR [--frame_w 230] [--cols 5] [--per_sheet 15]
"""
import argparse, json, os, subprocess, math
from PIL import Image, ImageDraw, ImageFont

FONT = None
for p in (r"C:\Windows\Fonts\msyhbd.ttc", r"C:\Windows\Fonts\msyh.ttc", r"C:\Windows\Fonts\arialbd.ttf"):
    if os.path.exists(p):
        FONT = p
        break

def probe(src):
    out = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                   'format=duration:stream=codec_type,duration', '-of', 'json', src],
                                  text=True, encoding='utf-8')
    info = json.loads(out)
    fd = float(info['format']['duration'])
    vd = min([float(s['duration']) for s in info['streams'] if s.get('codec_type') == 'video' and 'duration' in s] + [fd])
    return round(min(fd, vd), 3)

def grab(src, t, w, dst):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', f'{t:.2f}', '-i', src, '-frames:v', '1',
                    '-vf', f'scale={w}:-2', dst], capture_output=True)
    return os.path.exists(dst)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src_dir', required=True)
    ap.add_argument('--out_dir', required=True)
    ap.add_argument('--frame_w', type=int, default=230)
    ap.add_argument('--cols', type=int, default=5)
    ap.add_argument('--per_sheet', type=int, default=15)
    a = ap.parse_args()

    os.makedirs(a.out_dir, exist_ok=True)
    tmp = os.path.join(a.out_dir, '_t')
    os.makedirs(tmp, exist_ok=True)
    files = sorted([f for f in os.listdir(a.src_dir) if f.lower().endswith(('.mov', '.mp4'))])
    durs = {}
    cells = []  # (img, label)
    for i, f in enumerate(files, 1):
        src = os.path.join(a.src_dir, f)
        d = probe(src)
        durs[f] = d
        ts = [round(d * 0.40, 2)]
        if d > 10:
            ts.append(round(d * 0.75, 2))
        for t in ts:
            jpg = os.path.join(tmp, f'{i:03d}_{t:.2f}.jpg')
            if not grab(src, t, a.frame_w, jpg):
                continue
            im = Image.open(jpg).convert('RGB')
            bar = 26
            canvas = Image.new('RGB', (im.width, im.height + bar), (0, 0, 0))
            canvas.paste(im, (0, bar))
            dr = ImageDraw.Draw(canvas)
            font = ImageFont.truetype(FONT, 20) if FONT else None
            short = f.replace('IMG_', '').replace('.MOV', '')
            dr.text((4, 3), f'{i:02d}|{short}|{t:.1f}/{d:.0f}s', fill=(255, 235, 0), font=font)
            cells.append(canvas)
        print(f'{i:02d} {f} {d}s', flush=True)

    with open(os.path.join(a.out_dir, 'durs.json'), 'w', encoding='utf-8') as fp:
        json.dump(durs, fp, ensure_ascii=False, indent=2)

    for s in range(0, len(cells), a.per_sheet):
        chunk = cells[s:s + a.per_sheet]
        cw = max(c.width for c in chunk)
        ch = max(c.height for c in chunk)
        rows = math.ceil(len(chunk) / a.cols)
        sheet = Image.new('RGB', (cw * a.cols, ch * rows), (25, 25, 25))
        for k, c in enumerate(chunk):
            x = (k % a.cols) * cw
            y = (k // a.cols) * ch
            sheet.paste(c, (x, y))
        out = os.path.join(a.out_dir, f'pass1_{s // a.per_sheet + 1}.jpg')
        sheet.save(out, quality=82)
        print(f'SHEET {out} {sheet.width}x{sheet.height}', flush=True)

if __name__ == '__main__':
    main()
