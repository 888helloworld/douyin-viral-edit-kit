"""
prep_sdr_proxy.py - 精选库一次性 SDR 预转码母版生成器（render_viral.py 提速 3-5 倍）

原理：
  iPhone 4K 60fps HEVC HLG/HDR 原片每次渲染每个镜头都要 4K 解码 + 32-bit 浮点 CPU tonemap。
  本脚本在整理完 <批次>_精选\\ 后一次性把素材转成 1440px 宽、BT.709 SDR、原帧率高码率母版，
  存放在 <批次>_精选\\_sdr_cache\\<同名>.mp4。
  render_viral.py 会自动透明识别并优先读取 _sdr_cache，job_spec.json 零改动。

用法：
  python prep_sdr_proxy.py --src_dir "E:\\项目\\示例品牌视频剪辑\\demo_batch_selected"
  python prep_sdr_proxy.py --src_dir "E:\\项目\\示例品牌视频剪辑\\demo_batch_selected" --workers 2
"""
import argparse
import concurrent.futures
import os
import subprocess
import sys
import time

import render_viral

VIDEO_EXTS = {'.mov', '.mp4', '.m4v', '.mkv'}


def convert_one(src_path: str, dst_path: str, max_w: int = 1440, cq: int = 17) -> tuple:
    t0 = time.time()
    os.makedirs(os.path.dirname(dst_path), exist_ok=True)
    tmp_path = dst_path + '.tmp.mp4'
    cp = render_viral.color_prefix(src_path, is_sdr_proxy=False)
    vf = f"scale='min(iw,{max_w})':-2:flags=lanczos,{cp}format=yuv420p"

    def _run(use_gpu: bool):
        cmd = ['ffmpeg', '-y']
        if use_gpu:
            cmd += ['-hwaccel', 'cuda']
        cmd += ['-i', src_path, '-vf', vf]
        if use_gpu:
            cmd += ['-c:v', 'h264_nvenc', '-preset', 'p4', '-cq', str(cq), '-rc:v', 'vbr', '-b:v', '0']
        else:
            cmd += ['-c:v', 'libx264', '-preset', 'fast', '-crf', str(cq)]
        cmd += [
            '-pix_fmt', 'yuv420p', '-color_range', 'tv',
            '-colorspace', 'bt709', '-color_primaries', 'bt709', '-color_trc', 'bt709',
            '-an', '-movflags', '+faststart', tmp_path
        ]
        return subprocess.run(cmd, capture_output=True, text=True, encoding='utf-8', errors='replace')

    proc = _run(True)
    if proc.returncode != 0:
        proc = _run(False)
    if proc.returncode != 0:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        return os.path.basename(src_path), False, f"FFmpeg error: {proc.stderr[-300:]}"

    os.replace(tmp_path, dst_path)
    dt = time.time() - t0
    sz_mb = os.path.getsize(dst_path) / 1024 / 1024
    return os.path.basename(src_path), True, f"{dt:.1f}s ({sz_mb:.1f}MB)"


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description='Pre-transcode 4K HDR selected clips into 1440p SDR mezzanine cache')
    ap.add_argument('--src_dir', required=True, help='精选素材库目录，例如 <WORKSPACE_DIR>/demo_batch_selected')
    ap.add_argument('--width', type=int, default=1440, help='最大宽度（默认 1440，足够 1080p push/zoom 无损）')
    ap.add_argument('--cq', type=int, default=17, help='视觉无损质量值（默认 17）')
    ap.add_argument('--workers', type=int, default=2, help='并行数（默认 2，适配 RTX 3060 Ti）')
    ap.add_argument('--force', action='store_true', help='强制重转已存在的缓存')
    args = ap.parse_args()

    src_dir = os.path.abspath(args.src_dir)
    cache_dir = os.path.join(src_dir, '_sdr_cache')
    os.makedirs(cache_dir, exist_ok=True)

    tasks = []
    skipped = 0
    for fn in sorted(os.listdir(src_dir)):
        full = os.path.join(src_dir, fn)
        if not os.path.isfile(full):
            continue
        ext = os.path.splitext(fn)[1].lower()
        if ext not in VIDEO_EXTS:
            continue
        dst = os.path.join(cache_dir, os.path.splitext(fn)[0] + '.mp4')
        if not args.force and os.path.exists(dst) and os.path.getmtime(dst) >= os.path.getmtime(full) and os.path.getsize(dst) > 10000:
            skipped += 1
            continue
        tasks.append((full, dst))

    print(f"[SDR Cache] 目录: {src_dir} | 待转: {len(tasks)} 条 | 已缓存跳过: {skipped} 条 | 并行: {args.workers}")
    if not tasks:
        print("[OK] 全部素材已是最新 SDR 缓存。")
        return

    t_all = time.time()
    ok_n, fail_n = 0, 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = [ex.submit(convert_one, s, d, args.width, args.cq) for s, d in tasks]
        for fut in concurrent.futures.as_completed(futs):
            name, ok, info = fut.result()
            if ok:
                ok_n += 1
                print(f"  [OK {ok_n}/{len(tasks)}] {name} -> {info}")
            else:
                fail_n += 1
                print(f"  [FAIL] {name}: {info}")
    print(f"[DONE] 成功 {ok_n} / 失败 {fail_n}，总耗时 {time.time() - t_all:.1f}s -> {cache_dir}")
    if fail_n:
        sys.exit(1)


if __name__ == '__main__':
    main()
