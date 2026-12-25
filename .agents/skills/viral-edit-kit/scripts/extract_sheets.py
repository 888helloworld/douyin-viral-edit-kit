"""
Full-duration video probe & timestamped contact-sheet generator.
Usage:
  python extract_sheets.py --src_dir "<WORKSPACE_DIR>/demo_batch" --out_dir "./scratch"
  python extract_sheets.py --src_dir "<WORKSPACE_DIR>/demo_batch" --out_dir "./scratch" --clip "IMG_3001.MOV" --start 12 --end 18 --step 0.6
"""
import argparse, json, os, subprocess
from PIL import Image, ImageDraw


def probe_durations(src_dir: str) -> dict:
    durs = {}
    for f in sorted(os.listdir(src_dir)):
        if f.lower().endswith(('.mov', '.mp4')):
            p = os.path.join(src_dir, f)
            out = subprocess.check_output(
                ['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,duration', '-of', 'json', p],
                text=True, encoding='utf-8'
            )
            info = json.loads(out)
            fd = float(info['format']['duration'])
            vd = min([float(s['duration']) for s in info['streams'] if s.get('codec_type') == 'video' and 'duration' in s] + [fd])
            durs[f] = round(min(fd, vd), 3)
    return durs


def sample_clip_row(video_path: str, label: str, timestamps: list, tmp_dir: str, thumb_w: int = 160):
    imgs = []
    for t in timestamps:
        jpg = os.path.join(tmp_dir, f'{label}_{t:.2f}.jpg')
        subprocess.run(
            ['ffmpeg', '-y', '-ss', f'{t:.2f}', '-i', video_path, '-frames:v', '1', '-vf', f'scale={thumb_w}:-1', jpg],
            capture_output=True
        )
        if os.path.exists(jpg):
            im = Image.open(jpg)
            d = ImageDraw.Draw(im)
            d.rectangle([0, 0, thumb_w, 22], fill=(0, 0, 0))
            d.text((4, 4), f'{label[:9]} @{t:.1f}s', fill=(255, 235, 0))
            imgs.append(im)
    if not imgs:
        return None
    w = sum(i.width for i in imgs)
    h = max(i.height for i in imgs)
    row = Image.new('RGB', (w, h), (20, 20, 20))
    x = 0
    for i in imgs:
        row.paste(i, (x, 0))
        x += i.width
    return row


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src_dir', required=True)
    ap.add_argument('--out_dir', required=True)
    ap.add_argument('--clip', default=None, help='Inspect a single clip at fine steps')
    ap.add_argument('--start', type=float, default=0.0)
    ap.add_argument('--end', type=float, default=0.0)
    ap.add_argument('--step', type=float, default=0.8)
    args = ap.parse_args()

    os.makedirs(args.out_dir, exist_ok=True)
    tmp_dir = os.path.join(args.out_dir, '_thumbs_tmp')
    os.makedirs(tmp_dir, exist_ok=True)

    durs = probe_durations(args.src_dir)
    durs_path = os.path.join(args.out_dir, 'durs.json')
    with open(durs_path, 'w', encoding='utf-8') as fp:
        json.dump(durs, fp, ensure_ascii=False, indent=2)
    print(f'Saved {len(durs)} clip durations -> {durs_path}')

    if args.clip:
        dur = durs[args.clip]
        end = args.end if args.end > 0 else dur - 0.15
        ts = []
        t = args.start
        while t <= min(end, dur - 0.12):
            ts.append(round(t, 2))
            t += args.step
        # Split into rows of 7
        rows = []
        for idx in range(0, len(ts), 7):
            r = sample_clip_row(os.path.join(args.src_dir, args.clip), args.clip, ts[idx:idx+7], tmp_dir, 180)
            if r:
                rows.append(r)
        W = max(r.width for r in rows)
        H = sum(r.height for r in rows)
        sheet = Image.new('RGB', (W, H), (20, 20, 20))
        y = 0
        for r in rows:
            sheet.paste(r, (0, y))
            y += r.height
        out_jpg = os.path.join(args.out_dir, f'fine_{args.clip}.jpg')
        sheet.save(out_jpg, quality=86)
        print(f'Saved fine sheet -> {out_jpg}')
        return

    # Full-duration 7-point uniform sampling across 0 .. src_dur for ALL clips
    rows = []
    for name, dur in durs.items():
        usable = max(0.2, dur - 0.2)
        n_pts = 7 if dur >= 5.0 else 5
        ts = [round(usable * k / (n_pts - 1), 2) for k in range(n_pts)]
        r = sample_clip_row(os.path.join(args.src_dir, name), name, ts, tmp_dir, 160)
        if r:
            rows.append(r)

    chunk_size = 12
    for c_idx in range(0, len(rows), chunk_size):
        chunk = rows[c_idx:c_idx + chunk_size]
        W = max(r.width for r in chunk)
        H = sum(r.height for r in chunk)
        sheet = Image.new('RGB', (W, H), (20, 20, 20))
        y = 0
        for r in chunk:
            sheet.paste(r, (0, y))
            y += r.height
        out_jpg = os.path.join(args.out_dir, f'full_sheet_{c_idx // chunk_size + 1}.jpg')
        sheet.save(out_jpg, quality=85)
        print(f'Saved full-duration sheet -> {out_jpg}')


if __name__ == '__main__':
    main()
