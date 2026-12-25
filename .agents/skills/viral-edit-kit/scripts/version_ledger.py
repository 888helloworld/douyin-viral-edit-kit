# -*- coding: utf-8 -*-
"""多版本台账：把一批里所有 job_spec*.json 汇总成「哪一版用了哪些条、秒数」+ 跨版本去重检查 + 未使用素材。

用法
----
python version_ledger.py --batch_dir "<WORKSPACE_DIR>/demo_batch_混剪"
python version_ledger.py --batch_dir "<WORKSPACE_DIR>/demo_batch" --out "<WORKSPACE_DIR>/demo_batch/版本台账.md"

会递归找 <batch_dir> 下所有 job_spec*.json（如 _work/job_spec.json、_work/job_spec_B.json），
输出 版本台账.md：版本总览 / 素材使用矩阵 / 跨版本重复镜头 / 未使用素材 / 每版分镜明细。
"""
import argparse
import glob
import json
import os
from collections import defaultdict


def load_specs(batch_dir):
    specs = []
    for path in glob.glob(os.path.join(batch_dir, '**', 'job_spec*.json'), recursive=True):
        try:
            spec = json.load(open(path, encoding='utf-8'))
        except Exception as e:
            print(f'[skip] {path}: {e}')
            continue
        if 'shots' not in spec:
            continue
        out = os.path.basename(spec.get('out_mp4', path))
        ver = os.path.splitext(out)[0]
        specs.append(dict(ver=ver, path=path, spec=spec))
    specs.sort(key=lambda s: s['ver'])
    return specs


def short(name):
    """01_掀桶盖_..._IMG_3259.MOV -> 59 (无编号的保持原样)"""
    base = os.path.basename(name)
    num = base.split('_')[0]
    if num.isdigit():
        return f"{int(num):02d}"
    return base


def ckey(name):
    """素材统一 key：只取文件名，兼容 job_spec 里写 'demo_batch/xx.MOV' 或裸 'xx.MOV' 两种写法。"""
    return os.path.basename(str(name).replace('\\', '/'))


def intervals(spec):
    """(file, ss, dur) 列表"""
    return [(s['file'], float(s['ss']), float(s['dur'])) for s in spec['shots']]


def overlap(a, b):
    s = max(a[1], b[1])
    e = min(a[1] + a[2], b[1] + b[2])
    return max(0.0, e - s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--batch_dir', required=True)
    ap.add_argument('--out', default=None)
    a = ap.parse_args()
    batch = os.path.abspath(a.batch_dir)

    specs = load_specs(batch)
    out_md = a.out or os.path.join(batch, '版本台账.md')
    if not specs:
        with open(out_md, 'w', encoding='utf-8') as fp:
            fp.write('# 版本台账\n\n本批次还没有任何 `job_spec*.json`，说明还没剪出成片。\n')
        print('no spec ->', out_md)
        return

    # 所有素材（优先用 spec 里的 durs_json 全集）
    all_clips = []
    for s in specs:
        dj = s['spec'].get('durs_json')
        if dj and os.path.exists(dj):
            all_clips = list(json.load(open(dj, encoding='utf-8')).keys())
            break
    if not all_clips:
        seen = set()
        for s in specs:
            for f, _, _ in intervals(s['spec']):
                seen.add(f)
        all_clips = sorted(seen)

    use = {s['ver']: intervals(s['spec']) for s in specs}
    per_ver_files = {v: sorted({iv[0] for iv in ivs}) for v, ivs in use.items()}

    L = ['# 版本台账（自动生成，别手改）', '',
         f'- 批次：`{os.path.basename(batch)}`　版本数：**{len(specs)}**　素材池：**{len(all_clips)}** 条',
         '- 每版的唯一事实来源是同目录的 `job_spec*.json`（镜次、入点秒数、裁切坐标、字幕全在里面）。',
         '- 跨版本「重复镜头」= 同一素材且秒数区间重叠 > 0.35s，混剪做 A/B 版时应尽量避免。', '',
         '## 一、版本总览', '', '| 版本 | 时长 | 镜数 | 用了几条素材 | job_spec |', '|---|---|---|---|---|']
    for s in specs:
        sp = s['spec']
        L.append(f"| {s['ver']} | {sp.get('total_dur', '?')}s | {len(sp['shots'])} | "
                 f"{len(per_ver_files[s['ver']])} | `{os.path.relpath(s['path'], batch)}` |")

    L += ['', '## 二、素材使用矩阵（√=用过，数字=该版用了几镜）', '',
          '| 条号 | ' + ' | '.join(s['ver'] for s in specs) + ' |',
          '|---|' + '---|' * len(specs)]
    for clip in all_clips:
        cells = []
        for s in specs:
            n = sum(1 for iv in use[s['ver']] if ckey(iv[0]) == ckey(clip))
            cells.append(f'{n}' if n else '·')
        L.append(f'| {short(clip)} | ' + ' | '.join(cells) + ' |')

    # 跨版本重复（按素材聚合，一眼看出「整条复用」还是「换了秒数」）
    dups = []
    vers = [s['ver'] for s in specs]
    for i in range(len(vers)):
        for j in range(i + 1, len(vers)):
            A, B = vers[i], vers[j]
            keys_a = {}
            for f, ss, du in use[A]:
                keys_a.setdefault(ckey(f), []).append((ss, du))
            keys_b = {}
            for f, ss, du in use[B]:
                keys_b.setdefault(ckey(f), []).append((ss, du))
            for ck in sorted(set(keys_a) & set(keys_b)):
                shots_a = keys_a[ck]
                shots_b = keys_b[ck]
                total_ov = 0.0
                for sa, da in shots_a:
                    for sb, db in shots_b:
                        total_ov += overlap((ck, sa, da), (ck, sb, db))
                if total_ov <= 0.35:
                    continue
                kind = '完全复用' if sorted(shots_a) == sorted(shots_b) else '部分重叠'
                clip = next((c for c in all_clips if ckey(c) == ck), ck)
                dups.append((A, B, clip, len(shots_a), len(shots_b), total_ov, kind))
    L += ['', '## 三、跨版本重复镜头（同素材秒数重叠 > 0.35s）', '']
    if dups:
        L += ['| 版本对 | 条号 | A 版镜数 | B 版镜数 | 重叠合计 | 判定 |', '|---|---|---|---|---|---|']
        for A, B, f, na, nb, ov, kind in dups:
            L.append(f'| {A} ↔ {B} | {short(f)} | {na} | {nb} | {ov:.2f}s | **{kind}** |')
        full = sum(1 for d in dups if d[6] == '完全复用')
        L += ['', f'共 **{len(dups)}** 条素材重复（其中 **{full}** 条是原封不动整条复用）；'
                  f'做去重版时优先换掉「完全复用」那些，从下方「未使用」里挑同段落的替换镜。']
    else:
        L.append('没有重叠，各版本用的是不同秒数 ✓')

    used_any = {ckey(iv[0]) for s in specs for iv in use[s['ver']]}
    unused = [c for c in all_clips if ckey(c) not in used_any]
    L += ['', '## 四、还没用过的素材（下一版从这里挑）', '']
    if unused:
        L.append('、'.join(short(c) for c in unused))
    else:
        L.append('全部用过了——下一版得靠换秒数/换裁切来去重。')

    L += ['', '## 五、每版分镜明细', '']
    for s in specs:
        sp = s['spec']
        L += [f"### {s['ver']}　{sp.get('total_dur','?')}s / {len(sp['shots'])} 镜", '',
              '| # | 条号 | 素材 | 入点 | 时长 | crop | zoom/push | xfade |',
              '|---|---|---|---|---|---|---|---|']
        for k, sh in enumerate(sp['shots'], 1):
            L.append(f"| {k} | {short(sh['file'])} | {sh['file']} | {float(sh['ss']):.2f}s | "
                     f"{float(sh['dur']):.2f}s | ({sh.get('crop_x','-')},{sh.get('crop_y','-')}) | "
                     f"{sh.get('zoom',1.0)}/{sh.get('push',False)} | {sh.get('xfade',0)} |")
        L.append('')

    with open(out_md, 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(L) + '\n')
    print(f'ledger -> {out_md}')
    print(f'versions={len(specs)} dups={len(dups)} unused={len(unused)}')


if __name__ == '__main__':
    main()
