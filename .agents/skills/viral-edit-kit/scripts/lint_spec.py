"""
lint_spec.py - 示例品牌渲染前合规 + 工艺体检（把 GEMINI.md 的铁律变成代码）

用法:
  python lint_spec.py --spec job_spec_v1.json [job_spec_v2.json ...]     # 体检 job_spec（字幕 + 标题 + 工艺）
  python lint_spec.py --text "口播文案……"                                # 只查文案违禁词
  python lint_spec.py --text_file 文案.md
  python lint_spec.py --title "抖音标题" --title "封面主标题"
  python lint_spec.py --prompt "AI 视频提示词"                           # 查“孩子开口推销”
退出码: 有 error -> 1；只有 warn 或全通过 -> 0

被 render_viral.py / tts_volc.py / gen_ai_cover.py / gen_ai_keyframe.py 自动调用。
违禁词库: 同目录 banned_words.json（新增卡审词直接加一行）。弹窗图片不扫描。
"""
import argparse, json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
WORDS_JSON = os.path.join(HERE, 'banned_words.json')

_RULES = None


def _load_rules():
    global _RULES
    if _RULES is None:
        with open(WORDS_JSON, encoding='utf-8-sig') as f:
            data = json.load(f)
        rules = []
        for r in data['rules']:
            rules.append({**r, 're': re.compile(r['pattern'], re.IGNORECASE)})
        mp = data.get('minor_prompt_rule', {})
        _RULES = (rules, re.compile(mp.get('kid', '$^'), re.I), re.compile(mp.get('speech', '$^'), re.I))
    return _RULES


def strip_ass(txt: str) -> str:
    return re.sub(r'\{[^}]*\}', '', str(txt))


def check_text(text: str, where: str = '文案') -> list:
    """Return list of (level, msg) for banned words found in plain text."""
    rules, _, _ = _load_rules()
    text = strip_ass(text)
    out, seen = [], set()
    for r in rules:
        for m in r['re'].finditer(text):
            key = (r['pattern'], m.group(0), where)
            if key in seen:
                continue
            seen.add(key)
            s, e = max(0, m.start() - 8), min(len(text), m.end() + 8)
            ctx = text[s:e].replace('\n', ' ')
            out.append((r['level'], f"[{where}][{r['category']}] “{m.group(0)}” ← …{ctx}… | {r['reason']} | 建议: {r.get('suggest', '')}"))
    return out


def check_prompt_minor(prompt: str) -> list:
    """AI 视频/首帧提示词：孩子不能开口介绍/推销商品。"""
    _, kid_re, sp_re = _load_rules()
    raw = prompt or ''
    if not kid_re.search(raw):
        return []
    # Strip explicit negations like "不说话 / no talking / not speaking" before checking speech verbs
    cleaned = re.sub(
        r'(不|无|没有|不要|禁止|勿)\s*(说话|开口说|开口介绍|介绍|推荐|讲解|口播)'
        r'|(no|not|without|never|don\'t)\s+(talking|speaking|speech|dialogue|lip ?sync|introducing|recommending)',
        '',
        raw,
        flags=re.I,
    )
    m_sp = sp_re.search(cleaned)
    if m_sp:
        m_kid = kid_re.search(raw)
        return [('error', f"[AI提示词][未成年人推销] 提示词同时含孩子（{m_kid.group(0)}）和开口/介绍（{m_sp.group(0)}）"
                          f"：孩子只能喝、笑、展示产品，不能开口介绍或推销。提示词里请写 silent / no talking / not speaking。")]
    return []


# ---------------------------------------------------------------- source fps cache
def _probe_fps(path: str) -> float:
    try:
        out = subprocess.check_output(['ffprobe', '-v', 'error', '-select_streams', 'v:0',
                                       '-show_entries', 'stream=avg_frame_rate,r_frame_rate', '-of', 'json', path],
                                      text=True, encoding='utf-8', errors='replace')
        st = json.loads(out)['streams'][0]
        for k in ('avg_frame_rate', 'r_frame_rate'):
            n, d = st.get(k, '0/1').split('/')
            if float(d) > 0 and float(n) > 0:
                return float(n) / float(d)
    except Exception:
        pass
    return 0.0


def get_fps_map(src_dir: str, files: set, cache_path: str) -> dict:
    cache = {}
    if os.path.exists(cache_path):
        try:
            cache = json.load(open(cache_path, encoding='utf-8'))
        except Exception:
            cache = {}
    changed = False
    res = {}
    for fn in files:
        full = fn if os.path.isabs(fn) else os.path.join(src_dir, fn)
        if not os.path.exists(full):
            continue
        st = os.stat(full)
        key = f'{fn}|{st.st_size}|{int(st.st_mtime)}'
        if key not in cache:
            cache[key] = _probe_fps(full)
            changed = True
        res[fn] = cache[key]
    if changed:
        try:
            with open(cache_path, 'w', encoding='utf-8') as f:
                json.dump(cache, f, ensure_ascii=False, indent=0)
        except Exception:
            pass
    return res


# ---------------------------------------------------------------- spec lint
def lint_spec(spec, spec_name: str = 'spec') -> list:
    if isinstance(spec, str):
        spec_name = os.path.basename(spec)
        spec = json.load(open(spec, encoding='utf-8-sig'))
    issues = []
    E = lambda m: issues.append(('error', m))
    W = lambda m: issues.append(('warn', m))

    subs = spec.get('subs', [])
    shots = spec.get('shots', [])
    total = float(spec.get('total_dur', 0) or 0)

    # 1) 违禁词：逐句 + 整段拼接（防止一个词被拆在两句字幕里）
    for i, sb in enumerate(subs):
        issues += check_text(sb[2], f'字幕#{i+1} {float(sb[0]):.2f}s')
    joined = ''.join(strip_ass(sb[2]) for sb in subs)
    per_line = {m for lv, m in issues}
    for lv, m in check_text(joined, '字幕连读'):
        word = m.split('“')[1].split('”')[0]
        if not any(f'“{word}”' in x for x in per_line):
            issues.append((lv, m))
    for k in ('title', 'douyin_title', 'cover_title', 'cover_line1', 'cover_line2', 'script', 'voice_text'):
        if spec.get(k):
            issues += check_text(spec[k], k)
    for k in ('ai_prompt', 'i2v_prompt'):
        if spec.get(k):
            issues += check_prompt_minor(spec[k])

    # 2) 字幕时间轴
    prev_ed = -1.0
    for i, sb in enumerate(subs):
        st, ed = float(sb[0]), float(sb[1])
        if ed <= st:
            E(f'[字幕#{i+1}] 结束 {ed} ≤ 开始 {st}')
        if total and ed > total + 0.05:
            E(f'[字幕#{i+1}] 结束 {ed:.2f}s 超出总时长 {total:.2f}s')
        if st < prev_ed - 0.05:
            W(f'[字幕#{i+1}] 与上一句重叠 {prev_ed - st:.2f}s')
        prev_ed = ed
        plain = strip_ass(sb[2])
        vlen = sum(1.0 if ord(c) > 127 else 0.55 for c in plain)
        if vlen > 13.3:
            W(f'[字幕#{i+1}] “{plain}” 约 {vlen:.0f} 字，超过单行 12~13 字，会被自动拆成两段')

    # 2b) 字幕断词 / 数字百分比腰斩 / 高危同音错字硬拦截（ERROR 级，阻断渲染）
    BAD_STARTS = ('%', '.', '％', '倍', '毫克', '克', '以上', '的', '了')
    WHOLE_WORDS = (
        '90%以上', '5.5倍', '4.8倍', '589毫克', '100克', '10根', '3岁以上',
        '示例品牌B', '新西兰', '全脂乳粉', '牛初乳粉', '叶黄素酯', '万寿菊',
        '木糖醇', '白砂糖', '配料表', '钙含量', '蛋白质', '安全纸棒',
        '独立包装', '独立小包装', '礼盒装', '便携装',
        '生啃牛奶', '干嚼奶粉', '空口嚼奶粉', '不额外添加', '生产过程', '大约是',
        '小朋友', '幼儿园', '食品接触级', '全球食品创新奖百强', '草莓味', '蓝莓味',
        '纯牛奶', '水果味', '蓝莓粉', '草莓粉', '色素', '贴心', '保障', '好几盒', '咬开',
    )
    ASR_TYPOS = (
        '鸦片', '草似', '草色奶源', '全质乳粉', '牛奶盖', '叶黄素脂', '叶黄素质',
        '木糖纯', '万寿橘', '33岁', '生产牛奶', '松脆好养', '接触及', '挨几根',
        '地上一根', '光和星球', '纸邦',
    )
    plains = [strip_ass(sb[2]).strip() for sb in subs]
    for i, plain in enumerate(plains):
        if any(plain.startswith(bs) for bs in BAD_STARTS):
            E(f'[字幕#{i+1}] “{plain}” 以孤立符号/后缀开头（疑似前句数字或词组被腰斩）')
        for typo in ASR_TYPOS:
            if typo in plain:
                E(f'[字幕#{i+1}] “{plain}” 含高危 ASR 同音错字 “{typo}”')
        if i > 0:
            prev = plains[i - 1]
            # 数字/小数/百分比跨行被拆断
            if prev and plain and (prev[-1].isdigit() or prev[-1] in '.%％') and (plain[0].isdigit() or plain[0] in '.%％倍克'):
                E(f'[字幕#{i}→#{i+1}] 数字/单位被拆断：“{prev}” / “{plain}”')
            # 核心完整词跨行腰斩检测
            combo = prev + plain
            for w in WHOLE_WORDS:
                if w in combo and w not in prev and w not in plain:
                    E(f'[字幕#{i}→#{i+1}] 词组“{w}”被腰斩：“{prev}” / “{plain}”')

    # 3) 镜头工艺
    if shots:
        src_dir = spec.get('src_dir', '')
        files = set()
        for s in shots:
            files.add(s['file'])
            if s.get('split_h'):
                files.add(s['split_h']['file'])
        cache = os.path.join(os.path.dirname(spec.get('durs_json', '') or src_dir) or HERE, '_fps_cache.json')
        fps_map = get_fps_map(src_dir, files, cache)

        def _slow_check(idx, fn, speeds):
            fps = fps_map.get(fn, 0)
            slow = [v for v in speeds if v < 0.999]
            if slow and 0 < fps < 50:
                E(f'[镜头#{idx}] {fn} 源 {fps:.0f}fps 却慢放 {min(slow):.2f}x —— 24/30fps 素材禁止慢放（speed 必须 ≥1.0）')
            elif slow and fps >= 50 and fps * min(slow) < 42:
                W(f'[镜头#{idx}] {fn} {fps:.0f}fps×{min(slow):.2f}x 只剩 {fps*min(slow):.0f} 真帧 (<43)，可能发顿')

        t = 0.0
        shot_spans = []
        n_push = 0
        for i, s in enumerate(shots, 1):
            d = float(s['dur'])
            shot_spans.append((t, t + d, s['file']))
            t += d
            if s.get('speed_ramp'):
                sp = [float(x.get('speed', 1.0)) for x in s['speed_ramp']]
            else:
                sp = [float(s.get('speed', 1.0))]
            _slow_check(i, s['file'], sp)
            if s.get('split_h'):
                _slow_check(i, s['split_h']['file'], [float(s['split_h'].get('speed', 1.0))])
            if d < 1.0 or d > 3.0:
                W(f'[镜头#{i}] {s["file"]} 时长 {d:.2f}s 超出建议 1.15~2.8s')
            mo = str(s.get('motion', '') or ('push' if s.get('push') else '')).lower()
            if mo == 'push':
                n_push += 1
        if len(shots) >= 6 and n_push / len(shots) > 0.5:
            W(f'[运镜] {n_push}/{len(shots)} 镜都是 push（>50%），全片一直在慢推，节奏单调。建议 push ≤40%，其余用静止/手持/crash_zoom')
        if total and abs(t - total) > 0.35:
            E(f'[时长] 镜头时长合计 {t:.2f}s 与 total_dur {total:.2f}s 相差 {t-total:+.2f}s')
        crops = {(s.get('crop_x', 70), s.get('crop_y', 100)) for s in shots}
        if len(shots) >= 8 and len(crops) == 1:
            W('[构图] 所有镜头 crop_x/crop_y 完全相同，看起来没有逐镜调构图')

        # 4) 弹窗
        for j, p in enumerate(spec.get('popups', []), 1):
            ps, pd = float(p.get('start', 0)), float(p.get('dur', 1.0))
            if not (0.9 <= pd <= 1.3):
                W(f'[弹窗#{j}] 停留 {pd:.2f}s，规范 1.0~1.15s')
            img = p.get('img', '')
            full = img if os.path.isabs(img) else os.path.join(src_dir, img)
            if not os.path.exists(full):
                E(f'[弹窗#{j}] 图片不存在: {full}')
            for a, b, fn in shot_spans:
                if a < ps + pd and ps < b and '配料' in fn:
                    W(f'[弹窗#{j}] {ps:.2f}s 压在配料表镜头 {fn} 上，两种信息打架，建议挪到非关键镜头')
                    break

    if total > 40:
        W(f'[时长] 全片 {total:.1f}s，投千川主力建议 25~32s')
    return issues


def report(issues: list, title: str = '') -> int:
    errs = [m for lv, m in issues if lv == 'error']
    warns = [m for lv, m in issues if lv == 'warn']
    head = f'== LINT {title} ==' if title else '== LINT =='
    print(head)
    for m in errs:
        print('  ❌ ' + m)
    for m in warns:
        print('  ⚠️ ' + m)
    print(f'  结果: {len(errs)} error / {len(warns)} warn' + ('  ✅ 通过' if not errs else '  ⛔ 未通过'))
    return 1 if errs else 0


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument('--spec', nargs='*', default=[])
    ap.add_argument('--text', action='append', default=[])
    ap.add_argument('--text_file', action='append', default=[])
    ap.add_argument('--title', action='append', default=[])
    ap.add_argument('--prompt', action='append', default=[])
    a = ap.parse_args()
    rc = 0
    for sp in a.spec:
        rc |= report(lint_spec(sp), os.path.basename(sp))
    other = []
    for t in a.text:
        other += check_text(t, '文案')
    for tf in a.text_file:
        other += check_text(open(tf, encoding='utf-8-sig').read(), os.path.basename(tf))
    for t in a.title:
        other += check_text(t, '标题')
    for p in a.prompt:
        other += check_prompt_minor(p) + check_text(p, 'AI提示词')
    if a.text or a.text_file or a.title or a.prompt:
        rc |= report(other, '文案/标题/提示词')
    sys.exit(rc)


if __name__ == '__main__':
    main()
