"""
Batch-render job_spec*.json in a batch directory's _work_cut folder.
For each spec: render -> optional auto cover -> QA (with safe zone) -> version ledger -> copy to 已剪好的.

Usage:
  python batch_render.py --batch_dir "<WORKSPACE_DIR>/1120"
  python batch_render.py --batch_dir "<WORKSPACE_DIR>/1120" --pattern "job_spec_*_黄金版.json"
"""
import argparse, glob, json, os, shutil, subprocess, sys

SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch_dir', required=True, help='Batch directory (e.g. 1120)')
    ap.add_argument('--pattern', default='job_spec*.json', help='Glob pattern inside _work_cut to avoid rendering old drafts')
    ap.add_argument('--scripts_dir', default=SCRIPTS_DIR)
    ap.add_argument('--skip_qa', action='store_true')
    ap.add_argument('--skip_ledger', action='store_true')
    args = ap.parse_args()

    work_cut = os.path.join(args.batch_dir, '_work_cut')
    specs = sorted(glob.glob(os.path.join(work_cut, args.pattern)))
    if not specs:
        print(f'No {args.pattern} found in {work_cut}')
        sys.exit(1)

    print(f'=== BATCH RENDER: {len(specs)} spec(s) [pattern={args.pattern}] ===')
    for s in specs:
        print(f'  • {os.path.basename(s)}')

    成片_dir = os.path.join(args.batch_dir, '成片')
    root = os.path.dirname(args.batch_dir.rstrip('/\\'))
    已剪好 = os.path.join(root, '已剪好的')
    os.makedirs(成片_dir, exist_ok=True)
    os.makedirs(已剪好, exist_ok=True)

    results = []
    for spec_path in specs:
        name = os.path.basename(spec_path)
        print(f'\n{"=" * 60}\n  Rendering: {name}\n{"=" * 60}')
        try:
            subprocess.run(
                [sys.executable, os.path.join(args.scripts_dir, 'render_viral.py'),
                 '--spec', spec_path],
                check=True
            )
            spec = json.load(open(spec_path, encoding='utf-8-sig'))
            out_mp4 = spec.get('out_mp4', '')
            if os.path.isfile(out_mp4):
                dest = os.path.join(已剪好, os.path.basename(out_mp4))
                shutil.copy2(out_mp4, dest)
                print(f'  Copied -> {dest}')

                # Auto-generate cover if spec defines "cover": {"line1": "...", "line2": "...", "time": ..., "style": "capsule"}
                cov = spec.get('cover')
                if isinstance(cov, dict) and cov.get('line1'):
                    cov_cmd = [
                        sys.executable, os.path.join(args.scripts_dir, 'make_cover.py'),
                        '--video', out_mp4,
                        '--time', str(cov.get('time', spec.get('cover_time', 2.0))),
                        '--line1', str(cov['line1']),
                        '--line2', str(cov.get('line2', '')),
                        '--style', str(cov.get('style', 'capsule')),
                        '--sync_archive'
                    ]
                    subprocess.run(cov_cmd, check=True)

            results.append((name, 'OK', out_mp4))
        except Exception as e:
            results.append((name, 'FAIL', str(e)))
            print(f'  FAILED: {e}')

    if not args.skip_qa:
        print(f'\n{"=" * 60}\n  Running QA summary (with Douyin safe zone + anomaly check)...\n{"=" * 60}')
        try:
            subprocess.run(
                [sys.executable, os.path.join(args.scripts_dir, 'qa_summary.py'),
                 '--input_dir', 成片_dir,
                 '--sheet_dir', os.path.join(work_cut, 'qa'),
                 '--safe_zone', '--check_anomalies'],
                check=True
            )
        except Exception as e:
            print(f'  QA failed: {e}')

    if not args.skip_ledger:
        print(f'\n{"=" * 60}\n  Updating version ledger...\n{"=" * 60}')
        try:
            subprocess.run(
                [sys.executable, os.path.join(args.scripts_dir, 'version_ledger.py'),
                 '--batch_dir', args.batch_dir],
                check=True
            )
        except Exception as e:
            print(f'  Ledger failed: {e}')

    print(f'\n{"=" * 60}\n  BATCH SUMMARY\n{"=" * 60}')
    ok = sum(1 for _, s, _ in results if s == 'OK')
    for name, status, detail in results:
        emoji = 'OK' if status == 'OK' else 'FAIL'
        print(f'  [{emoji}] {name} -> {os.path.basename(detail) if status == "OK" else detail}')
    print(f'\n  {ok}/{len(results)} succeeded.')


if __name__ == '__main__':
    main()
