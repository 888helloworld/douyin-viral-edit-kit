# -*- coding: utf-8 -*-
"""批量给当天素材改名 + 生成素材清单（短视频剪辑项目每日开工第 1 步）。

用法
----
1) 先由模型看图写好计划（plan.json，按拍摄顺序排列）：
[
  {"old": "IMG_3198.MOV", "name": "空赠品杯_手转展示",
   "note": "空杯+绿盖，手推着转圈展示杯型", "act": "≈4.4s 起手转杯", "tier": "B"},
  ...
]
   tier: A=必用真动作 / B=好用 / C=备选同类 / D=废片

2) 预演（只校验、不改名、照写清单）：
   python rename_batch.py --src_dir "<WORKSPACE_DIR>/demo_batch" --plan ".../plan.json" --work_dir ".../_work_naming"
3) 真改：
   python rename_batch.py ... --apply
4) 改错了要回滚：
   python rename_batch.py --src_dir ... --work_dir ... --undo

规则：新名 = {两位序号}_{内容}_{原文件主干}.MOV
     序号=拍摄先后，所以按文件名排序仍是拍摄顺序；原主干保留，随时能追溯回原素材。
"""
import argparse
import json
import os
import sys

VIDEO_EXT = ('.mov', '.mp4', '.m4v', '.avi', '.mkv')


def probe_dur(path):
    import subprocess
    try:
        out = subprocess.check_output(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration:stream=codec_type,duration',
             '-of', 'json', path], text=True, encoding='utf-8')
        info = json.loads(out)
        fd = float(info['format']['duration'])
        vd = min([float(s['duration']) for s in info['streams']
                  if s.get('codec_type') == 'video' and 'duration' in s] + [fd])
        return round(min(fd, vd), 3)
    except Exception:
        return None


def list_clips(src_dir):
    return sorted([f for f in os.listdir(src_dir) if f.lower().endswith(VIDEO_EXT)])


def build(src_dir, plan):
    clips = list_clips(src_dir)
    olds = [p['old'] for p in plan]
    if len(olds) != len(set(olds)):
        raise SystemExit('plan 里有重复的 old')
    missing = [o for o in olds if o not in clips]
    extra = [c for c in clips if c not in set(olds)]
    if missing:
        raise SystemExit(f'plan 里这些文件不存在（可能已经改过名了）：{missing[:5]} 共{len(missing)}条')
    if extra:
        raise SystemExit(f'这些素材没写进 plan：{extra[:5]} 共{len(extra)}条 —— 必须全部覆盖')

    rows = []
    for i, p in enumerate(plan, 1):
        stem, ext = os.path.splitext(p['old'])
        new = f"{i:02d}_{p['name']}_{stem}{ext}"
        rows.append(dict(idx=i, old=p['old'], new=new, name=p['name'],
                         note=p.get('note', ''), act=p.get('act', ''), tier=p.get('tier', 'C'),
                         dur=probe_dur(os.path.join(src_dir, p['old']))))
    if len({r['new'] for r in rows}) != len(rows):
        raise SystemExit('生成的新文件名有重复')
    for r in rows:
        dst = os.path.join(src_dir, r['new'])
        if os.path.exists(dst):
            raise SystemExit(f'目标文件已存在，拒绝覆盖：{r["new"]}')
    return rows


def write_catalog(src_dir, rows, batch):
    tiers = {}
    for r in rows:
        tiers[r['tier']] = tiers.get(r['tier'], 0) + 1
    total = sum(r['dur'] or 0 for r in rows)
    lines = [f'# {batch} 素材清单（自动命名版）', '',
             f'- 素材目录：`{batch}/`（{len(rows)} 条 / {total/60:.1f} 分钟，已按「序号_内容_原编号」改名）',
             f'- 分级：**A** 必用真动作({tiers.get("A",0)}) / **B** 好用({tiers.get("B",0)}) / '
             f'**C** 备选同类({tiers.get("C",0)}) / **D** 废片({tiers.get("D",0)})',
             '- 「动作区间」标 `≈` 的只是采样点粗定位，正式剪前用 `fine_sheet.py` 6 帧细查确认入点。', '',
             '| # | 新文件名 | 时长 | 内容 | 动作区间 | 级 |',
             '|---|---|---|---|---|---|']
    for r in rows:
        dur = f"{r['dur']:.1f}s" if r['dur'] else '?'
        lines.append(f"| {r['idx']:02d} | {r['new']} | {dur} | {r['note']} | {r['act'] or '—'} | **{r['tier']}** |")
    lines += ['', '## A 级真动作（优先用）', '',
              ', '.join(f"{r['idx']:02d}" for r in rows if r['tier'] == 'A') or '（无）',
              '', '## 不可用', '',
              ', '.join(f"{r['idx']:02d}" for r in rows if r['tier'] == 'D') or '（无）',
              '', f'对照表：`_work_naming/rename_map.json`（新名↔原名↔时长）']
    path = os.path.join(src_dir, '素材清单.md')
    with open(path, 'w', encoding='utf-8') as fp:
        fp.write('\n'.join(lines) + '\n')
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--src_dir', required=True, help='当天素材目录，如 <WORKSPACE_DIR>/demo_batch')
    ap.add_argument('--plan', help='命名计划 json（--undo 时不需要）')
    ap.add_argument('--work_dir', required=True, help='中间产物目录，如 <src>/_work_naming')
    ap.add_argument('--apply', action='store_true', help='真正改名；不加则只校验+写清单')
    ap.add_argument('--undo', action='store_true', help='按 rename_map.json 把名字改回去')
    a = ap.parse_args()
    src = os.path.abspath(a.src_dir)
    work = os.path.abspath(a.work_dir)
    os.makedirs(work, exist_ok=True)
    batch = os.path.basename(src.rstrip('\\/'))
    map_path = os.path.join(work, 'rename_map.json')

    if a.undo:
        rows = json.load(open(map_path, encoding='utf-8'))
        for r in rows:
            old = os.path.join(src, r['old'])
            new = os.path.join(src, r['new'])
            if os.path.exists(new) and not os.path.exists(old):
                os.rename(new, old + '.undoing')
        for r in rows:
            old = os.path.join(src, r['old'])
            if os.path.exists(old + '.undoing'):
                os.rename(old + '.undoing', old)
        print(f'UNDO {len(rows)} files -> {src}')
        return

    if not a.plan:
        raise SystemExit('缺少 --plan')
    plan = json.load(open(a.plan, encoding='utf-8'))
    rows = build(src, plan)

    if a.apply:
        for r in rows:                      # 两段式，避免新名与旧名互换时撞车
            os.rename(os.path.join(src, r['old']), os.path.join(src, r['old'] + '.renaming'))
        for r in rows:
            os.rename(os.path.join(src, r['old'] + '.renaming'), os.path.join(src, r['new']))

    json.dump(rows, open(map_path, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    json.dump({r['new']: r['dur'] for r in rows},
              open(os.path.join(work, 'durs_renamed.json'), 'w', encoding='utf-8'),
              ensure_ascii=False, indent=1)
    cat = write_catalog(src, rows, batch)
    print(f'{"RENAMED" if a.apply else "DRY-RUN"} {len(rows)} files')
    print(f'catalog -> {cat}')


if __name__ == '__main__':
    main()
