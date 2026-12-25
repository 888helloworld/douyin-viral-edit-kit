#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
火山引擎（豆包）声音复刻 & 语音合成（TTS v3）脚本
默认使用：真人播客女（YOUR_VOICE_ID_FEMALE）、正常倍速（speech_rate=0）、seed-icl-2.0

用法示例：
1. 直接把文案合成为音频：
   python tts_volc.py --text "文案内容..." --out "<WORKSPACE_DIR>/每日音频/1121/take1.mp3"

2. 从文本文件读取文案合成：
   python tts_volc.py --text_file "copy.txt" --out "take1.mp3"

3. 上传新的语音样本复刻音色（可选）：
   python tts_volc.py --clone_audio "sample.wav" --speaker "YOUR_VOICE_ID_FEMALE" --demo_text "试听文案"
"""

import argparse
import base64
import json
import os
import sys
import urllib.error
import urllib.request
import uuid

from secrets_loader import get_secret
import lint_spec

DEFAULT_SPEAKER = "YOUR_VOICE_ID_FEMALE"  # 真人播客女正常倍速
DEFAULT_RESOURCE_ID = "seed-icl-2.0"

TTS_URL = "https://openspeech.bytedance.com/api/v3/tts/unidirectional"
CLONE_URL = "https://openspeech.bytedance.com/api/v3/tts/voice_clone"


def synthesize_tts(
    text: str,
    out_path: str,
    api_key: str = "",
    speaker: str = DEFAULT_SPEAKER,
    resource_id: str = DEFAULT_RESOURCE_ID,
    fmt: str = "mp3",
    sample_rate: int = 24000,
    speech_rate: int = 0,
    emotion: str = "",
    emotion_scale: int = 4,
    context_text: str = "",
) -> str:
    """调用火山引擎 v3 单向流式 TTS 接口将文案合成为音频文件"""
    text = text.strip()
    if not text:
        raise ValueError("合成文案不能为空")

    req = urllib.request.Request(TTS_URL, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Api-Key", api_key)
    req.add_header("X-Api-Resource-Id", resource_id)
    req.add_header("X-Api-Request-Id", str(uuid.uuid4()))

    audio_params = {
        "format": fmt,
        "sample_rate": sample_rate,
        "speech_rate": speech_rate,  # 0 = 1.0x 正常倍速，30 ≈ 1.3x
    }
    if emotion:
        audio_params["emotion"] = emotion
        audio_params["emotion_scale"] = emotion_scale

    req_params = {
        "text": text,
        "speaker": speaker,
        "audio_params": audio_params,
    }
    if context_text:
        req_params["additions"] = json.dumps(
            {"context_texts": [context_text]}, ensure_ascii=False
        )

    body = {
        "user": {"uid": "viral-edit_viral_edit"},
        "req_params": req_params,
    }

    audio_chunks = []
    try:
        with urllib.request.urlopen(
            req, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=60
        ) as resp:
            raw_lines = resp.read().decode("utf-8", errors="replace").splitlines()
            for line in raw_lines:
                line = line.strip()
                if not line:
                    continue
                obj = json.loads(line)
                code = obj.get("code", 0)
                if code not in (0, 20000000):
                    raise RuntimeError(f"TTS 合成异常: code={code}, msg={obj.get('message')}")
                b64_data = obj.get("data")
                if b64_data:
                    audio_chunks.append(base64.b64decode(b64_data))
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {err_body}") from e

    if not audio_chunks:
        raise RuntimeError("TTS 未返回任何音频数据")

    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    audio_bytes = b"".join(audio_chunks)
    with open(out_path, "wb") as f:
        f.write(audio_bytes)

    print(f"[OK] 语音合成完成: {out_path} ({len(audio_bytes) / 1024:.1f} KB)")
    return out_path


def clone_voice(
    audio_path: str,
    speaker: str = DEFAULT_SPEAKER,
    api_key: str = "",
    language: int = 0,
    demo_text: str = "示例食品A，配料只有莱阳秋月梨，清甜好喝。",
    enable_denoise: bool = False,
    disable_norm: bool = True,
) -> dict:
    """调用火山引擎 v3 音色注册（声音复刻）接口"""
    if not os.path.isfile(audio_path):
        raise FileNotFoundError(f"找不到音频样本: {audio_path}")

    ext = os.path.splitext(audio_path)[1].lower().lstrip(".")
    if not ext:
        ext = "wav"

    with open(audio_path, "rb") as f:
        b64_audio = base64.b64encode(f.read()).decode("ascii")

    req = urllib.request.Request(CLONE_URL, method="POST")
    req.add_header("Content-Type", "application/json")
    req.add_header("X-Api-Key", api_key)
    req.add_header("X-Api-Request-Id", str(uuid.uuid4()))

    body = {
        "speaker_id": speaker,
        "audio": {
            "data": b64_audio,
            "format": ext,
        },
        "language": language,
        "extra_params": {
            "demo_text": demo_text,
            "enable_audio_denoise": enable_denoise,
            "disable_volume_normalization": disable_norm,
        },
    }

    try:
        with urllib.request.urlopen(
            req, data=json.dumps(body, ensure_ascii=False).encode("utf-8"), timeout=120
        ) as resp:
            result = json.loads(resp.read().decode("utf-8", errors="replace"))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return result
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"HTTP {e.code}: {err_body}") from e


def main():
    parser = argparse.ArgumentParser(description="火山引擎声音复刻 & TTS 语音合成工具")
    parser.add_argument("--text", type=str, help="要合成的文案文本")
    parser.add_argument("--text_file", type=str, help="要合成的文案文件路径(UTF-8)")
    parser.add_argument("--out", type=str, help="输出音频文件路径 (.mp3 / .wav)")
    parser.add_argument("--speaker", type=str, default=DEFAULT_SPEAKER, help="音色 ID (默认 YOUR_VOICE_ID_FEMALE 真人播客女)")
    parser.add_argument("--api_key", type=str, default="", help="火山引擎 X-Api-Key（留空则自动读环境变量 VOLC_TTS_API_KEY 或 secrets.json）")
    parser.add_argument("--skip_lint", action="store_true", help="跳过违禁词预检（默认开启拦截）")
    parser.add_argument("--resource_id", type=str, default=DEFAULT_RESOURCE_ID, help="资源 ID (默认 seed-icl-2.0)")
    parser.add_argument("--format", type=str, default="mp3", choices=["mp3", "wav", "pcm", "ogg_opus"], help="输出音频格式")
    parser.add_argument("--sample_rate", type=int, default=24000, help="采样率 (默认 24000)")
    parser.add_argument("--speech_rate", type=int, default=0, help="语速 (-50~100，默认 0 为正常 1.0 倍速，30 约为 1.3 倍速)")
    parser.add_argument("--emotion", type=str, default="", help="情感标签，如 excited / happy / neutral / angry / sad")
    parser.add_argument("--emotion_scale", type=int, default=4, help="情感强度 (1~5，默认 4)")
    parser.add_argument("--context", type=str, default="", help="自然语言语气控制指令，如 '用兴奋、充满激情的口播语气说'")
    parser.add_argument("--clone_audio", type=str, help="若需重新上传音频样本注册复刻音色，传入样本路径")
    parser.add_argument("--demo_text", type=str, default="示例食品A，配料只有莱阳秋月梨，清甜好喝。", help="音色注册试听文本")
    args = parser.parse_args()

    api_key = get_secret("VOLC_TTS_API_KEY", args.api_key)

    if args.clone_audio:
        clone_voice(
            audio_path=args.clone_audio,
            speaker=args.speaker,
            api_key=api_key,
            demo_text=args.demo_text,
        )
        return

    text = args.text
    if args.text_file:
        with open(args.text_file, "r", encoding="utf-8") as f:
            text = f.read()

    if not text or not args.out:
        parser.error("TTS 合成需提供 --text (或 --text_file) 以及 --out 输出路径")

    if not args.skip_lint:
        issues = lint_spec.check_text(text, "TTS口播文案")
        if lint_spec.report(issues, "TTS合规预检") != 0:
            raise SystemExit("⛔ 口播文案触发违禁词，已拦截 TTS 合成！请修改文案后重试（调试可加 --skip_lint）。")

    ext = os.path.splitext(args.out)[1].lower().lstrip(".")
    fmt = ext if ext in ("mp3", "wav", "pcm") else args.format

    synthesize_tts(
        text=text,
        out_path=args.out,
        api_key=api_key,
        speaker=args.speaker,
        resource_id=args.resource_id,
        fmt=fmt,
        sample_rate=args.sample_rate,
        speech_rate=args.speech_rate,
        emotion=args.emotion,
        emotion_scale=args.emotion_scale,
        context_text=args.context,
    )


if __name__ == "__main__":
    main()
