# Douyin Viral Edit Kit

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.10+](https://img.shields.io/badge/Python-3.10%2B-3776AB.svg)](https://www.python.org/)
[![FFmpeg + NVENC](https://img.shields.io/badge/FFmpeg-60fps%20NVENC-007808.svg)](https://ffmpeg.org/)
[![AI Agent Skill](https://img.shields.io/badge/Agent%20Skill-Ready-8A2BE2.svg)](.agents/skills/viral-edit-kit/SKILL.md)

一套面向**抖音 / 千川高转化带货短视频**的端到端自动化剪辑管线与 AI Agent 技能包（Agent Skill）。

通过声明式 JSON 分镜配置（`job_spec.json`），将**素材抽帧清点、4K HLG HDR 转 1440p SDR 高速母版缓存、10ms RMS 气口收紧、FunASR 毫秒级强对齐高亮字幕、全链路广告法合规预检、60fps NVENC 硬件渲染、安全区异常质检与 AI 无损封面直出**整合为一条可复现、可批量扩展的工程流水线。

---

## 核心特性

- **声明式 JSON 驱动剪辑（告别手写 FFmpeg）**
  - 一份 `job_spec.json` 定义镜头入点/时长、运镜（`push` / `pull` / `crash_zoom` / `pan_left` / `pan_right`）、三段曲线变速（`speed_ramp`）、左右冷暖分屏（`split_h`）、防抖（`vidstab`）、Q 弹圆角悬浮卡片（`popups`）、单镜校色与多套色彩预设。
- **4K HDR → 1440p SDR 高速母版缓存（提速 3–5×）**
  - `prep_sdr_proxy.py` 一次性将手机拍摄的 4K 10-bit HLG HDR 素材转为高码率 SDR 母版存入 `_sdr_cache/`，渲染脚本透明命中；支持 `--draft` 极速草稿（360×640 @15fps，~10 秒/条）先审片再出 1080×1920 @60fps 终版。
- **毫秒级音画字幕强对齐（零吞字、零漂移）**
  - `tighten_audio.py` 内置 10ms RMS 气口掐紧 + 阿里 FunASR（`SenseVoiceSmall` + Forced Alignment），支持 `--batch` 单次加载模型批量处理，自动生成带明黄关键词高亮的 ASS 字幕。
- **全链路合规与工艺硬拦截**
  - `lint_spec.py` + `banned_words.json` 在配音、字幕、标题、封面、渲染前自动扫描绝对化用语、功效词、拉踩词与低帧率慢放风险，提前拦截违规与卡顿隐患。
- **ASMR 物理拟音混音 & AI 封面直出**
  - `mix_sfx.py` 帧级精准叠加物理动作拟音（零 BGM 保持纯净口播）；`gen_ai_cover.py` 对接 OpenAI-compatible 图像编辑接口直出正中 65% 安全区无损 `.png` 封面，同时提供 `make_cover.py` 本地代码渲染兜底。
- **内置全品类爆款文案与合规实战手册**
  - `docs/` 收录 [TuanLe 五步法脚本框架](docs/爆款短视频脚本框架-TuanLe五步法.md) 与 [抖音爆款口播与发布文案合规实战手册（全品类通用版）](docs/抖音爆款口播与发布文案合规实战手册-全品类通用版.md)（含 GB 7718-2025 食品标签新规与发布前 12 项自检）。

---

## 流水线架构

```mermaid
flowchart LR
    A[原始 4K 素材] --> B[make_sheets.py\n总览抽帧]
    B --> C[rename_batch.py\n批量命名 + 清单]
    C --> D[prep_sdr_proxy.py\n1440p SDR 缓存]
    E[口播文案 / 录音] --> F[tts_volc.py\n可选声音复刻]
    F --> G[tighten_audio.py\n掐气口 + FunASR 对齐]
    G --> H[mix_sfx.py\nASMR 拟音混音]
    D & H --> I[lint_spec.py\n合规与工艺体检]
    I --> J[render_viral.py\n--draft 草稿 -> 60fps 终版]
    J --> K[qa_summary.py\n安全区与黑帧/静音质检]
    J --> L[gen_ai_cover.py\n无损 AI 封面直出]
```

---

## 目录结构

```text
douyin-viral-edit-kit/
├─ README.md
├─ LICENSE
├─ requirements.txt
├─ secrets.example.json                      # 密钥配置模板（请复制为 secrets.json 并填入本地 Key）
├─ docs/
│  ├─ 爆款短视频脚本框架-TuanLe五步法.md        # 故事心理学与情绪弧线框架
│  └─ 抖音爆款口播与发布文案合规实战手册-全品类通用版.md  # 全品类口播、发布文案、合规红线与投流排障
└─ .agents/skills/viral-edit-kit/
   ├─ SKILL.md                               # AI Agent 标准作业程序（SOP）
   └─ scripts/
      ├─ make_sheets.py                      # 批量生成总览缩略图拼图
      ├─ fine_sheet.py                       # 重点素材细粒度抽帧
      ├─ rename_batch.py                     # 批量重命名 + 素材清单生成 + 一键回滚
      ├─ prep_sdr_proxy.py                   # 4K HLG HDR -> 1440p SDR 母版缓存
      ├─ tts_volc.py                         # 火山引擎声音复刻 TTS v3 合成
      ├─ ark_audio.py                        # 物理拟音（ASMR / SFX）生成
      ├─ tighten_audio.py                    # 10ms RMS 气口收紧 + FunASR 强对齐字幕
      ├─ mix_sfx.py                          # 帧级卡点拟音混音
      ├─ lint_spec.py                        # 违禁词、帧率、构图与运镜预检
      ├─ banned_words.json                   # 抖音/千川合规违禁词规则库
      ├─ render_viral.py                     # 60fps NVENC 爆款渲染核心引擎
      ├─ batch_render.py                     # 多版本批量渲染 + QA + 归档
      ├─ qa_summary.py                       # ffprobe 指标表 + 安全区框线 + 黑帧/静音检测
      ├─ gen_ai_cover.py                     # AI 爆款无损 PNG 封面直出
      ├─ make_cover.py                       # 本地 Pillow 胶囊/经典风格封面兜底
      ├─ gen_ai_keyframe.py                  # AI 场景首帧图生成
      ├─ version_ledger.py                   # 多版本去重率统计与台账记录
      └─ secrets_loader.py                   # 环境变量 / 本地 secrets.json 安全加载器
```

---

## 快速开始

### 1. 环境准备

- **Python** 3.10+
- **FFmpeg**（需在 `PATH` 中，推荐带 NVIDIA NVENC 硬件编码与 `libass` 支持）
- 字体：推荐安装 **思源黑体 Heavy（Source Han Sans CN Heavy）**

```bash
git clone <YOUR_REPO_URL>
cd douyin-viral-edit-kit
pip install -r requirements.txt
```

### 2. 配置本地密钥（不提交至 Git）

将根目录 `secrets.example.json` 复制到 `.agents/skills/viral-edit-kit/secrets.json`（已默认加入 `.gitignore`），或通过系统环境变量注入：

```bash
cp secrets.example.json .agents/skills/viral-edit-kit/secrets.json
```

支持的环境变量：
- `VOLC_TTS_API_KEY`：声音复刻 TTS 接口密钥（仅使用 `tts_volc.py` 时需要）
- `AI_COVER_API_KEY` / `AI_COVER_API_BASE`：AI 封面生图接口密钥与地址（仅使用 `gen_ai_cover.py` 时需要）
- `ARK_API_KEY`：ASMR 拟音生成接口密钥（仅使用 `ark_audio.py` 时需要）

> 纯本地剪辑、抽帧、FunASR 字幕对齐、渲染与质检**无需任何云端 API Key**，开箱即用。

### 3. 标准 5 步出片流程

```bash
# 1) 素材抽总览图 & 预转 SDR 高速母版缓存
python .agents/skills/viral-edit-kit/scripts/make_sheets.py --src_dir ./footage --out_dir ./footage/_work_naming/sheets
python .agents/skills/viral-edit-kit/scripts/prep_sdr_proxy.py --src_dir ./footage

# 2) 音频掐气口 + FunASR 强对齐字幕
python .agents/skills/viral-edit-kit/scripts/tighten_audio.py --audio ./voice.mp3 --out_dir ./footage/_work_cut

# 3) 先跑极速草稿审片（~10秒）
python .agents/skills/viral-edit-kit/scripts/render_viral.py --spec ./footage/_work_cut/job_spec.json --draft

# 4) 确认无误后渲染 1080x1920 @60fps 终版
python .agents/skills/viral-edit-kit/scripts/render_viral.py --spec ./footage/_work_cut/job_spec.json

# 5) 自动化安全区与异常质检
python .agents/skills/viral-edit-kit/scripts/qa_summary.py --input_dir ./footage/output --sheet_dir ./footage/_work_cut/qa --safe_zone --check_anomalies
```

---

## 安全与合规声明

- 本仓库**不包含任何 API Key、Token、私有音色 ID 或真实商业素材/品牌数据**；所有密钥均通过本地 `secrets.json` 或环境变量注入。
- 内置违禁词规则库与合规手册仅供内容创作自检参考，实际投放请以平台最新审核规则及国家相关法规为准。使用 AI 生成配音或画面时，请按《人工智能生成合成内容标识办法》规范标识。

## License

[MIT License](LICENSE)
