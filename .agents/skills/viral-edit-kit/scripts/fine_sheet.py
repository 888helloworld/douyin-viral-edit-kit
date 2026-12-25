"""Fine multi-frame strips for a chosen list of clips (full duration coverage).
Usage: python fine_sheet.py --src_dir D --out_dir D --clips a.MOV,b.MOV --frames 6 --w 150 --per_sheet 5
"""
import argparse, json, os, subprocess, math
from PIL import Image, ImageDraw, ImageFont

FONT = r"C:\Windows\Fonts\msyh.ttc"

def probe(src):
    out = subprocess.check_output(['ffprobe', '-v', 'error', '-show_entries',
                                   'format=duration:stream=codec_type,duration', '-of', 'json', src],
                                  text=True, encoding='utf-8')
    info = json.loads(out)
    fd = float(info['format']['duration'])
    return round(fd, 3)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src_dir', required=True)
    ap.add_argument('--out_dir', required=True)
    ap.add_argument('--clips', required=True)
    ap.add_argument('--frames', type=int, default=6)
    ap.add_argument('--w', type=int, default=150)
    ap.add_argument('--per_sheet', type=int, default=5)
    ap.add_argument('--tag', default='fine')
    a = ap.parse_args()
    os.makedirs(a.out_dir, exist_ok=True)
    tmp = os.path.join(a.out_dir, '_tf')
    os.makedirs(tmp, exist_ok=True)
    strips = []
    for name in a.clips.split(','):
        name = name.strip()
        src = os.path.join(a.src_dir, name)
        d = probe(src)
        n = a.frames
        ts = [round((d - 0.15) * k / (n - 1), 2) for k in range(n)]
        ims = []
        for t in ts:
            jpg = os.path.join(tmp, f'{name}_{t:.2f}.jpg')
            subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', f'{t:.2f}', '-i', src,
                            '-frames:v', '1', '-vf', f'scale={a.w}:-2', jpg], capture_output=True)
            if os.path.exists(jpg):
                im = Image.open(jpg).convert('RGB')
                bar = 24
                c = Image.new('RGB', (im.width, im.height + bar), (0, 0, 0))
                c.paste(im, (0, bar))
                dr = ImageDraw.Draw(c)
                dr.text((3, 2), f'{name.replace("IMG_","").replace(".MOV","")}@{t:.1f}s',
                        fill=(255, 235, 0), font=ImageFont.truetype(FONT, 18))
                ims.append(c)
        if ims:
            w = sum(i.width for i in ims)
            h = max(i.height for i in ims)
            row = Image.new('RGB', (w, h), (25, 25, 25))
            x = 0
            for i in ims:
                row.paste(i, (x, 0))
                x += i.width
            strips.append(row)
    for s in range(0, len(strips), a.per_sheet):
        chunk = strips[s:s + a.per_sheet]
        W = max(r.width for r in chunk)
        H = sum(r.height for r in chunk)
        sheet = Image.new('RGB', (W, H), (25, 25, 25))
        y = 0
        for r in chunk:
            sheet.paste(r, (0, y))
            y += r.height
        out = os.path.join(a.out_dir, f'{a.tag}_{s // a.per_sheet + 1}.jpg')
        sheet.save(out, quality=84)
        print(f'SHEET {out} {sheet.width}x{sheet.height}')

if __name__ == '__main__':
    main()
