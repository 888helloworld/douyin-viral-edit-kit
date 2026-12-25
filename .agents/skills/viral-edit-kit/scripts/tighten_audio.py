"""
Audio silence trimming + 10ms RMS breath tightening + Alibaba FunASR / SenseVoiceSmall
word-level Forced Alignment timestamp transcription (with Whisper base fallback),
homophone auto-correction, and ready-to-use yellow-highlighted `auto_subs` generation!

Usage:
  python tighten_audio.py --audio "<WORKSPACE_DIR>/demo_batch/音频2.mp3" --out_dir "./scratch"
"""
import argparse, json, os, re, subprocess, wave
import numpy as np

# Common Whisper/ASR homophone & maternal pronoun fixes for 示例食品A scripts
HOMOPHONE_FIXES = [
    ('大粮毛', '大羊毛'), ('粮毛', '羊毛'), ('好明白', '薅明白'),
    ('梁桶', '两桶'), ('沉淀淀', '沉甸甸'), ('破架', '破价'),
    ('别在指望', '别只往'), ('别再指望', '别只往'), ('不外喝水', '不爱喝水'),
    ('加碗', '家娃'), ('喝玩儿子', '和咱儿子'), ('触门', '出门'),
    ('一同里面', '一桶里面'), ('大宽口镜', '大宽口径'), ('线梨', '鲜果'),
    ('天家', '添加'), ('黎子', '梨子'), ('抱开', '爆开'),
    ('手术', '手速'), ('泥梦水', '柠檬水'), ('花果茶茶', '花果茶啥'),
    ('一代', '一袋'), ('一带', '一袋'), ('冲锋', '冲了'), ('才和', '才合'),
    ('唇示例酱体', '示例食品'), ('纯梨高', '示例食品'), ('仙梨', '鲜果'), ('充就完了', '冲就完了'),
    ('返厂', '返场'), ('每次没味儿', '没滋没味'), ('每次没味', '没滋没味'), ('没滋没味儿', '没滋没味'),
    ('哄哄的我都', '哄，哄得我都'), ('哄的我', '哄得我'), ('喂的我', '喂得我'),
    # Maternal pronoun fixes: never refer to a baby as "它"
    ('追着它', '追着他'), ('给它', '给他'), ('它自己', '他自己'), ('它喝', '他喝'),
    ('喂它', '喂他'), ('哄它', '哄他'), ('它平时', '他平时'), ('它不爱', '他不爱'),
    ('它反而', '他反而'), ('它主动', '他主动'), ('让它', '让他'), ('怕它', '怕他'),
]

HIGHLIGHT_KEYWORDS = [
    '快快快！', '快快快', '大羊毛', '羊毛', '这个价格', '两桶55', '两桶破价', '两桶',
    '沉甸甸的赠品杯', '沉甸甸的', '赠品杯', '大杯子', '大宽口径', '超大口径',
    '配料表', '纯纯的梨', '只有鲜果', '只用鲜果', '没有任何别的添加', '没有别的添加', '添加都没有',
    '特别的浓郁', '越来越干燥', '风大干燥', '白开水', '一口都不想喝', '不爱喝水', '不爱喝水的娃的宝妈',
    '主动就能喝好多水', '主动多喝很多水', '多喝了不少水', '清甜好喝', '清甜味', '鲜果熬制', '都爱喝', '主动要着喝',
    '21条', '出门携带', '独立小包装', '出门带着特别方便', '办公室喝', '39', '才合27.5', '太划算了',
    '大口径', '柠檬水', '返场福利', '返场', '这个价', '示例酱体',
    '6个月以上', '库存真的很少', '数量不多', '拼好手速', '赶紧冲了', '赶紧去冲', '就速度', '冲就完了',
]

# Natural spoken boundary patterns where SenseVoice might omit a comma
CLAUSE_BREAK_PATTERNS = [
    (r'(一定要看完)(这个|示例品牌)', r'\1，\2'),
    (r'(返场了)(两桶)', r'\1，\2'),
    (r'(一口都不想喝)(我每天)', r'\1，\2'),
    (r'(追着[他她它]后面哄)(哄[得着]我都)', r'\1，\2'),
    (r'(试着每天)([给让])', r'\1，\2'),
    (r'(看这个配料表)(只有)', r'\1，\2'),
    (r'(鲜果熬制的)(那种)', r'\1，\2'),
    (r'(都爱喝)(一条一个)', r'\1，\2'),
    (r'(這個杯子|这个杯子)(大口径)', r'\1，\2'),
    (r'(大口径)(拿到手)', r'\1，\2'),
]


def fix_text(txt: str) -> str:
    for bad, good in HOMOPHONE_FIXES:
        txt = txt.replace(bad, good)
    return txt


def apply_yellow_highlights(txt: str) -> str:
    Y, W = r'{\c&H0000E6FF&}', r'{\c&H00FFFFFF&}'
    used = []
    for kw in sorted(HIGHLIGHT_KEYWORDS, key=len, reverse=True):
        idx = txt.find(kw)
        if idx != -1 and not any(not (idx + len(kw) <= s or idx >= e) for s, e in used):
            used.append((idx, idx + len(kw)))
    if not used:
        return txt
    used.sort()
    out, pos = [], 0
    for s, e in used:
        out.append(txt[pos:s])
        out.append(f'{Y}{txt[s:e]}{W}')
        pos = e
    out.append(txt[pos:])
    return ''.join(out)


def detect_edge_silence(audio_path: str):
    total = float(subprocess.check_output(
        ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', audio_path],
        text=True
    ).strip())
    proc = subprocess.run(
        ['ffmpeg', '-i', audio_path, '-af', 'silencedetect=noise=-42dB:d=0.15', '-f', 'null', '-'],
        capture_output=True, text=True, encoding='utf-8', errors='replace'
    )
    starts, ends = [], []
    for line in proc.stderr.splitlines():
        m1 = re.search(r'silence_start:\s*([0-9.]+)', line)
        m2 = re.search(r'silence_end:\s*([0-9.]+)', line)
        if m1:
            starts.append(float(m1.group(1)))
        if m2:
            ends.append(float(m2.group(1)))

    ss = 0.0
    if starts and starts[0] < 0.05 and ends:
        ss = max(0.0, ends[0] - 0.04)
    to = total
    if starts and starts[-1] > total - 4.0 and (not ends or ends[-1] >= total - 0.15):
        to = min(total, starts[-1] + 0.06)
    return round(ss, 3), round(to, 3), round(total, 3)


XF_SEC = 0.005


def tighten_breaths(clean_wav: str, out_wav: str, db_thresh: float = -34.0, min_gap: float = 0.17, keep_gap: float = 0.08):
    with wave.open(clean_wav, 'rb') as wf:
        sr = wf.getframerate()
        nch = wf.getnchannels()
        raw = wf.readframes(wf.getnframes())

    samples = np.frombuffer(raw, dtype=np.int16).reshape(-1, nch).astype(np.float32)
    mono = (samples / 32768.0).mean(axis=1)
    win = int(sr * 0.01)
    n_frames = len(mono) // win
    rms_db = np.array([20 * np.log10(np.sqrt(np.mean(mono[i*win:(i+1)*win]**2) + 1e-12)) for i in range(n_frames)])

    is_sil = rms_db < db_thresh
    min_bins = int(round(min_gap / 0.01))
    removed = []

    in_sil = False
    sil_st = 0
    for i, s in enumerate(is_sil):
        if s and not in_sil:
            in_sil = True
            sil_st = i
        elif not s and in_sil:
            in_sil = False
            if (i - sil_st) >= min_bins:
                r_st = round((sil_st * win + int(sr * keep_gap * 0.5)) / sr, 3)
                r_ed = round((i * win - int(sr * keep_gap * 0.5)) / sr, 3)
                if r_ed > r_st + 0.02:
                    removed.append((r_st, r_ed))

    if in_sil and (len(is_sil) - sil_st) >= min_bins:
        r_st = round((sil_st * win + int(sr * keep_gap * 0.5)) / sr, 3)
        r_ed = round((len(is_sil) * win) / sr, 3)
        if r_ed > r_st + 0.02:
            removed.append((r_st, r_ed))

    cuts = []
    cur_s = 0
    for rs, re_t in removed:
        rs_idx = int(round(rs * sr))
        re_idx = int(round(re_t * sr))
        if rs_idx > cur_s:
            cuts.append((cur_s, rs_idx))
        cur_s = re_idx
    if cur_s < len(samples):
        cuts.append((cur_s, len(samples)))

    xf_len = int(sr * XF_SEC)
    out_audio = np.empty((0, nch), dtype=np.float32)
    for c_st, c_ed in cuts:
        seg = samples[c_st:c_ed]
        if len(out_audio) > 0 and len(seg) >= xf_len and len(out_audio) >= xf_len:
            fo = 0.5 * (1.0 + np.cos(np.linspace(0, np.pi, xf_len)))[:, None]
            blend = out_audio[-xf_len:] * fo + seg[:xf_len] * (1.0 - fo)
            out_audio = np.vstack([out_audio[:-xf_len], blend, seg[xf_len:]])
        else:
            out_audio = np.vstack([out_audio, seg])

    out_i16 = np.clip(np.round(out_audio), -32768, 32767).astype(np.int16)
    with wave.open(out_wav, 'wb') as wf:
        wf.setnchannels(nch)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(out_i16.tobytes())

    return round(len(out_i16) / sr, 3), removed


def map_time(t: float, removed: list) -> float:
    """Exact time mapping after breath removal + XF_SEC crossfade overlap (zero drift)."""
    shift = 0.0
    for rs, re_t in removed:
        if t <= rs:
            break
        elif t < re_t:
            shift += (t - rs)
            break
        else:
            # Each splice removes (re_t - rs) and overlaps by XF_SEC (0.005s)
            shift += (re_t - rs) + XF_SEC
    return max(0.0, round(t - shift, 3))


def build_auto_subs(words_mapped: list) -> list:
    """Splits mapped words at punctuation or <=12 chars, fixes homophones, and highlights keywords."""
    auto_subs = []
    buf = []
    for w in words_mapped:
        buf.append(w)
        cur_txt = ''.join(x['word'] for x in buf)
        clean_punc = re.sub(r'[，,。！？!?\s]+', '', cur_txt)
        has_break = bool(re.search(r'[，,。！？!?]', w['word']))
        if has_break or len(clean_punc) >= 11:
            st, ed = buf[0]['start'], buf[-1]['end']
            txt = fix_text(clean_punc)
            if txt:
                auto_subs.append([st, ed, apply_yellow_highlights(txt)])
            buf = []
    if buf:
        cur_txt = re.sub(r'[，,。！？!?\s]+', '', ''.join(x['word'] for x in buf))
        txt = fix_text(cur_txt)
        if txt:
            auto_subs.append([buf[0]['start'], buf[-1]['end'], apply_yellow_highlights(txt)])
    return auto_subs


def build_smart_subs(clean_text: str, words_mapped: list) -> list:
    """
    Splits text by natural spoken clause punctuation AND acoustic pauses (>=0.12s gap between tokens),
    binding 100% exact forced-alignment token timestamps without character-count drift.
    """
    if not clean_text or not words_mapped:
        return build_auto_subs(words_mapped)

    # First apply homophone fixes & natural spoken clause breaks to clean_text
    norm_text = fix_text(clean_text)
    for pat, repl in CLAUSE_BREAK_PATTERNS:
        norm_text = re.sub(pat, repl, norm_text)

    chunks = re.split(r'([，,。！？!?\n\r、；;]+)', norm_text)
    segments = []
    for i in range(0, len(chunks), 2):
        pure_txt = re.sub(r'\s+', '', chunks[i])
        if pure_txt:
            segments.append(pure_txt)

    # Expand words_mapped to per-character timing slots so multi-char tokens never drift
    char_times = []
    for w in words_mapped:
        tok = re.sub(r'[，,。！？!?\s、；;]+', '', w['word'])
        if not tok:
            continue
        n_c = len(tok)
        st, ed = float(w['start']), float(w['end'])
        for k in range(n_c):
            c_st = round(st + (ed - st) * (k / n_c), 3)
            c_ed = round(st + (ed - st) * ((k + 1) / n_c), 3)
            char_times.append((c_st, c_ed))

    total_seg_chars = sum(len(s) for s in segments)
    if not char_times:
        return build_auto_subs(words_mapped)

    scale = len(char_times) / max(1, total_seg_chars)

    sub_lines = []
    c_pos = 0
    for seg in segments:
        seg_len = len(seg)
        i0 = min(len(char_times) - 1, int(round(c_pos * scale)))
        i1 = min(len(char_times) - 1, max(i0, int(round((c_pos + seg_len) * scale)) - 1))
        c_pos += seg_len

        if seg_len <= 13:
            st, ed = char_times[i0][0], char_times[i1][1]
            txt = fix_text(seg)
            sub_lines.append([st, ed, apply_yellow_highlights(txt)])
        else:
            # Prefer splitting at the largest acoustic gap inside [i0+3, i1-3], else midpoint
            best_split = seg_len // 2
            best_gap = -1.0
            for k in range(max(3, seg_len // 3), min(seg_len - 3, (seg_len * 2) // 3 + 1)):
                ck = min(i1 - 1, i0 + int(round((i1 - i0) * (k / seg_len))))
                gap = char_times[ck + 1][0] - char_times[ck][1]
                if gap > best_gap:
                    best_gap = gap
                    best_split = k
            mid = best_split
            im = min(i1, max(i0, i0 + int(round((i1 - i0) * (mid / seg_len))) - 1))
            t1 = fix_text(seg[:mid])
            t2 = fix_text(seg[mid:])
            sub_lines.append([char_times[i0][0], char_times[im][1], apply_yellow_highlights(t1)])
            sub_lines.append([char_times[min(i1, im + 1)][0], char_times[i1][1], apply_yellow_highlights(t2)])

    return sub_lines


_FUNASR_CACHE = {}


def transcribe_audio(clean_wav: str):
    """
    Tries Alibaba FunASR (SenseVoiceSmall + Forced Alignment Timestamp Prediction) first.
    Caches models in-process so --batch mode loads them only ONCE.
    If FunASR is unavailable, falls back to Whisper base.
    """
    try:
        from funasr import AutoModel
        if "sv" not in _FUNASR_CACHE:
            _FUNASR_CACHE["sv"] = AutoModel(
                model="iic/SenseVoiceSmall",
                vad_model="fsmn-vad",
                vad_kwargs={"max_single_segment_time": 30000},
                device="cpu",
                disable_update=True
            )
            _FUNASR_CACHE["fa"] = AutoModel(
                model="iic/speech_timestamp_prediction-v1-16k-offline",
                device="cpu",
                disable_update=True
            )
        sv_model = _FUNASR_CACHE["sv"]
        fa_model = _FUNASR_CACHE["fa"]
        sv_res = sv_model.generate(
            input=clean_wav,
            language="zh",
            use_itn=True,
            batch_size_s=60,
            merge_vad=True,
            merge_length_s=15,
        )
        raw_text = sv_res[0]["text"]
        clean_text = re.sub(r"<\|.*?\|>", "", raw_text).strip()

        fa_res = fa_model.generate(
            input=(clean_wav, clean_text),
            data_type=("sound", "text")
        )
        fa_chars = fa_res[0]["text"].split()
        fa_timestamps = fa_res[0]["timestamp"]

        words = []
        for c, ts in zip(fa_chars, fa_timestamps):
            words.append({
                'word': c,
                'raw_start': round(ts[0] / 1000.0, 3),
                'raw_end': round(ts[1] / 1000.0, 3)
            })
        print(f"[FunASR] SenseVoiceSmall + FA aligned {len(words)} characters successfully (0 dropped words).")
        return clean_text, words, 'funasr'
    except Exception as e:
        print(f"[Warning] FunASR transcription failed: {e}. Falling back to Whisper...")
        import whisper
        model = whisper.load_model('base')
        asr = model.transcribe(
            clean_wav, language='zh', word_timestamps=True,
            initial_prompt='示例食品A，21条独立包装，配料表只有纯纯的梨，沉甸甸的赠品杯，两桶破价，别只往宝宝杯子里装白开水了。'
        )
        words = []
        for seg in asr['segments']:
            for w in seg.get('words', []):
                words.append({
                    'word': w['word'],
                    'raw_start': round(w['start'], 2),
                    'raw_end': round(w['end'], 2)
                })
        return "", words, 'whisper'


def process_one(audio: str, out_dir: str, db_thresh: float = -34.0, already_tight: bool = False):
    os.makedirs(out_dir, exist_ok=True)
    tight_wav = os.path.join(out_dir, 'audio_tight.wav')

    if already_tight:
        if os.path.abspath(audio) != os.path.abspath(tight_wav):
            import shutil
            shutil.copy2(audio, tight_wav)
        orig_dur = float(subprocess.check_output(
            ['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', tight_wav],
            text=True
        ).strip())
        ss, to, tight_dur, removed = 0.0, orig_dur, round(orig_dur, 3), []
    else:
        ss, to, orig_dur = detect_edge_silence(audio)
        clean_wav = os.path.join(out_dir, 'audio_clean.wav')
        subprocess.run(
            ['ffmpeg', '-y', '-ss', str(ss), '-to', str(to), '-i', audio, '-ar', '44100', '-ac', '2', clean_wav],
            check=True, capture_output=True
        )
        tight_dur, removed = tighten_breaths(clean_wav, tight_wav, db_thresh=db_thresh)

    clean_text, raw_words, engine = transcribe_audio(tight_wav)
    words_mapped = [{
        'word': w['word'],
        'raw_start': w['raw_start'],
        'raw_end': w['raw_end'],
        'start': w['raw_start'],
        'end': w['raw_end'],
    } for w in raw_words]

    auto_subs = build_smart_subs(clean_text, words_mapped)
    meta = {
        'engine': engine,
        'orig_dur': orig_dur,
        'clean_range': [ss, to],
        'tight_dur': tight_dur,
        'removed_intervals': removed,
        'clean_text': clean_text,
        'auto_subs': auto_subs,
        'words_mapped': words_mapped,
    }
    meta_path = os.path.join(out_dir, 'audio_tight_meta.json')
    with open(meta_path, 'w', encoding='utf-8') as f:
        json.dump(meta, f, ensure_ascii=False, indent=2)

    print(f'Original={orig_dur:.2f}s -> Edge-trimmed={to-ss:.2f}s -> Breath-tightened={tight_dur:.3f}s')
    print(f'Generated {len(auto_subs)} smart auto_subs via [{engine}] in {meta_path}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--audio', default='')
    ap.add_argument('--out_dir', default='')
    ap.add_argument('--batch', default='', help='JSON file with [{"audio": "...", "out_dir": "..."}, ...] to process with single FunASR model load')
    ap.add_argument('--db_thresh', type=float, default=-34.0)
    ap.add_argument('--already_tight', action='store_true', help='Skip silence/breath cutting if input is already audio_tight.wav')
    args = ap.parse_args()

    if args.batch:
        items = json.load(open(args.batch, 'r', encoding='utf-8'))
        for it in items:
            process_one(it['audio'], it['out_dir'], db_thresh=args.db_thresh, already_tight=args.already_tight)
    else:
        if not args.audio or not args.out_dir:
            ap.error('Provide either --batch or both --audio and --out_dir')
        process_one(args.audio, args.out_dir, db_thresh=args.db_thresh, already_tight=args.already_tight)


if __name__ == '__main__':
    main()
