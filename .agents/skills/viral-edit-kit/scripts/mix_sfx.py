"""
Mix sound effects with tightened voiceover audio.
Reads sfx_map.json (array of {file, onset, volume}) + audio_tight.wav → outputs audio_mix.wav.
The output duration exactly matches tight_dur so render_viral.py's audio-length assertion passes.

Usage:
  python mix_sfx.py --tight_wav "audio_tight.wav" --sfx_map "sfx_map.json" --out "audio_mix.wav"
"""
import argparse, json, os, subprocess, sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--tight_wav', required=True, help='Voiceover audio (breath-tightened)')
    ap.add_argument('--sfx_map', required=True, help='JSON array of {file, onset, volume}')
    ap.add_argument('--out', required=True, help='Output mixed wav')
    ap.add_argument('--tight_dur', type=float, default=0, help='Force output duration (auto-detected if 0)')
    args = ap.parse_args()

    sfx_entries = json.load(open(args.sfx_map, encoding='utf-8-sig'))
    tight_dur = args.tight_dur
    if tight_dur <= 0:
        tight_dur = float(subprocess.check_output(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=nw=1:nk=1', args.tight_wav], text=True).strip())

    if not sfx_entries:
        import shutil
        shutil.copy2(args.tight_wav, args.out)
        print(f'No SFX entries — copied voiceover as-is → {args.out}')
        return

    inputs = ['-i', args.tight_wav]
    for entry in sfx_entries:
        inputs.extend(['-i', entry['file']])

    n = len(sfx_entries)
    filters = []
    labels = ['[0:a]']
    for i, entry in enumerate(sfx_entries):
        onset_ms = int(round(float(entry.get('onset', 0)) * 1000))
        vol = float(entry.get('volume', 1.35))
        label = f'[sfx{i}]'
        filters.append(f'[{i + 1}:a]adelay={onset_ms}|{onset_ms},volume={vol}{label}')
        labels.append(label)

    mix_in = ''.join(labels)
    filters.append(
        f'{mix_in}amix=inputs={n + 1}:duration=first:normalize=0,'
        f'atrim=0:{tight_dur:.3f},apad=whole_dur={tight_dur:.3f}[out]'
    )

    cmd = ['ffmpeg', '-y'] + inputs + [
        '-filter_complex', ';'.join(filters),
        '-map', '[out]', '-ar', '44100', '-ac', '2', args.out
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')
    if proc.returncode != 0:
        raise RuntimeError(f'FFmpeg SFX mix failed:\n{proc.stderr[-1500:]}')

    out_dur = float(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration',
         '-of', 'default=nw=1:nk=1', args.out], text=True).strip())
    print(f'Mixed {n} SFX + voiceover → {args.out} ({out_dur:.3f}s, target {tight_dur:.3f}s)')


if __name__ == '__main__':
    main()
