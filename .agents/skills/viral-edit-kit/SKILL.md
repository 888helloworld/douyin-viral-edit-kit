---
name: viral-edit-kit
description: >-
  End-to-end Douyin high-converting short-video editing pipeline for 全品类短视频带货素材.
  Activate this skill whenever editing, re-cutting, color-grading, or batch-producing videos in this workspace.
  Provides automated scripts for thumbnail contact sheets, SDR mezzanine cache, compliance linting, 10ms RMS breath tightening, homophone correction,
  yellow-highlight single-line subtitles, 60fps NVENC rendering, vidstab stabilization, speed adjustment, and QA.
---

# 抖音爆款短视频自动化剪辑 SOP

> **核心原则**：
> 1. **严禁手写裸 FFmpeg 拼接/字幕/调色命令！** 全部封装在 `scripts/` Python 脚本中。
> 2. 只需两件事：**① 看缩略图挑“真动作”秒数；② 填写 `job_spec.json` 交付渲染脚本**。

---

## 第零步：每日开工（用户说「开始剪辑」= 照此执行）

1. **定位素材目录**：`<WORKSPACE_DIR>\<今天MMDD>`。找不到则列出最近修改的文件夹供确认，不拿前一天顶替。
2. **建中间目录**：
   - `<批次>\_work_naming\`（缩略图、`plan.json`、`rename_map.json`）
   - `<批次>\_work_cut\`（`audio_tight.wav`、`job_spec*.json`、`audit*.jpg`）
   - 成片统一输出至 `<批次>\成片\<批次>_<标签>.mp4`，并自动复制至根目录 `已剪好的\`。
3. **抽总览图**：
   ```powershell
   python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\make_sheets.py" --src_dir "<批次目录>" --out_dir "<批次>\_work_naming\sheets"
   ```
4. **重点条细查**（仅 A 级候选，一次 ≤5 条）：
   ```powershell
   python "...\scripts\fine_sheet.py" --src_dir "<批次目录>" --out_dir "<批次>\_work_naming\sheets" --clips "IMG_3213.MOV" --frames 6 --w 168 --per_sheet 5 --tag fineA
   ```
5. **批量重命名**：
   ```powershell
   python "...\scripts\rename_batch.py" --src_dir "<批次目录>" --plan "<批次>\_work_naming\plan.json" --work_dir "<批次>\_work_naming" --apply
   ```
   格式：`{两位序号}_{≤10字内容}_{原主干}.MOV`。脚本自动生成 `<批次>\素材清单.md`。
6. **素材清洗与去死段（先整理好素材，再进剪辑）**：
   - 建独立精选库 `<批次>_精选\`（原 `<批次>\` 丝毫不动，保留可回退）。
   - **保丰富度原则**：同场景不同角度、不同机位及可用备用构图**全部无损保留**，严禁“多选一”删光角度。
   - **只清两类问题**（优先用本地 Python 关键帧动态扫描定位，0 Token 消耗）：
     1. **剔除真废片**：`<1s` 误触、手指挡镜、纯静止无动作空镜；
     2. **长素材裁去死段/穿帮**：砍掉拍地板/三脚架等穿帮段，以及头尾发呆、中间长时间静止死水，用 `hevc_nvenc -cq 18` 保留 60fps 导出。
   - 生成 `<批次>_精选\素材清单.md` 与 `_work_naming\durs.json`。
   - **必跑 SDR 预转码母版缓存（开剪前硬步骤，提速 3–5 倍）**：无论本批素材是否做过 `rename_batch`（即便已在手机上初筛直接开剪），**在开始批量渲染前必须先对原片目录跑一次**：
     ```powershell
     python "...\scripts\prep_sdr_proxy.py" --src_dir "<素材目录或<批次>_精选>"
     ```
     将 4K HLG HDR 一次性预转为 1440p SDR 高码率母版存入同目录 `_sdr_cache\`（原片不动、`render_viral.py` 自动透明命中、草稿 5–8 秒 / 60fps 终版 20–30 秒）。
     **整理完建议新开空白会话**，直接读 `<批次>_精选\` 进入下一步剪辑（最省 Token）。
7. **处理口播音频**（支持直接用火山引擎声音复刻 API 将文案合成为语音，或取 `每日音频\<今天MMDD>\` 最新录音）：
   - **A. 文案直接合成语音（默认音色 `YOUR_VOICE_ID_FEMALE` 真人播客女正常倍速，备选 `YOUR_VOICE_ID_ALT` 真人播客女）**：
     ```powershell
     python "...\scripts\tts_volc.py" --text "<口播文案>" --out "<WORKSPACE_DIR>\每日音频\<MMDD>\<音频名>.mp3"
     ```
   - **B. 掐气口 + 强对齐字幕**：
     ```powershell
     python "...\scripts\tighten_audio.py" --audio "<每日音频\<MMDD>\<最新录音>>" --out_dir "<批次>\_work_cut"
     ```
   输出 `audio_tight.wav` 与 `audio_tight_meta.json`（内置阿里 FunASR SenseVoiceSmall + 毫秒级强对齐，彻底消灭吞字漏字，含精确 `tight_dur` 与已标黄字的 `auto_subs`；自动回退 Whisper）。

---

## 第一步：选片规则（避坑红线）

- **老素材参考库**：若复用 demo_batch/demo_batch 素材，按需查阅 [demo_batch_clip_catalog.md](./references/demo_batch_clip_catalog.md)；新素材批次无需加载老库。
- **开场 0.5 秒黄金食欲钩子**：严禁用静态手托塑料桶开场！首镜必须使用**高能微距美食慢放特写**（如 36 号 `9.7s` 琥珀金汤拉丝流下 + `speed: 0.78`），0.5 秒强力抓眼锁住完播率。
- **「真下坠拉丝 + 物理状态改变」铁律（严砍前摇与静止挂口废段）**：实拍素材前几秒往往是找姿势、比划阶段。入点 `ss` 必须选在物理状态剧烈发生的一瞬间：
  - **挤膏**：必须清晰看到**黑亮浓膏持续往下掉落、拉出明显长丝滴入白勺或杯中**（如 15 号 `17.0s`、18 号 `11.6s`），严禁选“膏体挂在袋口不动/还没掉下去”的闷段！
  - **掀盖**：必须看到盖子完整离开杯口露出大口径；
  - **冲水**：必须看到水流猛冲激荡成琥珀金汤；
  - **吸饮**：必须看到宝宝仰头大口吸饮大笑。
- **音画字幕 1:1 绝对语义咬合（所听即所见）**：
  - 讲到“不爱喝白水/没滋没味” ↔ 画面必须是小女孩推杯托腮不想喝；
  - 讲到“它反而自己主动喝” ↔ 画面必须是小女孩捧杯吸饮大笑；
  - 讲到“配料表只有纯鲜果无添加” ↔ 画面特写对准桶身配料表；
  - 讲到“赠品杯大口径质感好” ↔ 画面必须是双手掀开硅胶盖展示杯型细节；
  - 讲到“每条独立小包装出门方便” ↔ 画面必须是手伸入桶中抓取条包。
- **主体清晰合焦铁律（严禁虚焦/发糊镜头与截图）**：整理精选库、剪辑选镜、截取封面底帧或 AI 产品参考图时，必须确保**主体完全合焦、文字与边缘锐利清晰**；主体失焦、对焦拉风箱或动态模糊的废镜直接剔除不用，截取参考图/封面必须先做锐度筛选并目视确认清晰度。
- **严禁跨 SKU 串台**：示例食品（demo_batch）与节日礼盒款（demo_batch_2）各自只选本产品线素材与白名单弹窗，不得混用。

---

## 第二步：分镜节奏与参数指南

### 1. 「多手法丝滑高转化」爆款节奏（2026-11-21 定稿）
- **节奏与张弛（告别 1.0x 匀速幻灯片）**：全片 **14~17 镜**，单镜 **1.15s ~ 2.8s**。围绕促成交卖点灵活混搭快慢变速、多向运镜、左右对比分屏、跳切放大与多样转场，全程丝滑不抽搐。
- **动态变速 + 丝滑帧率死红线**：
  - **慢放（`"speed": 0.72~0.85`）**：放大食欲拉丝、冲水金汤、配料表清晰展示。**死红线：只允许对 60fps 实拍 MOV 做慢放（保留 ≥43fps 原生真帧）；24fps/30fps 素材（如小女孩/小男孩 MP4）严禁慢放（必须 `speed >= 1.0`）！**
  - **快进（`"speed": 1.25~1.65`）**：压缩掀桶盖/抓条包/转桶等过程演示，提升爽感与信息密度。
  - **三段平缓曲线变速（`"speed_ramp"`）**：冲水/挤膏采用三段平滑梯度（如 `[{"dur":0.5,"speed":1.45},{"dur":0.5,"speed":1.05},{"dur":0.7,"speed":0.8}]`），快冲入画、流畅刹慢，绝不陡降卡顿。
  - **严禁生硬硬定格**：配料表信任点用 `0.72x` 丝滑慢放 + `"motion": "push"`，既有清晰停留感又全程流动丝滑。
- **多向运镜库（`"motion"`，兼容旧 `"push": true`）**：
  - `"push"`：缓动慢推 `1.00→1.06`（三脚架标配）；
  - `"pull"`：缓动微拉远 `1.08→1.00`（结尾桶阵+赠品杯全景阵大气收口）；
  - `"crash_zoom"`：0.35s 柔顺急推 `1.00→1.12`（卡“拍两桶送赠品杯”等福利重音）；
  - `"pan_right"` / `"pan_left"`：在 `zoom: 1.25` 画幅上横扫满桌 42 条包装（配合 `crop_y` 裁净无关背景海报）。
- **左右冷暖对比分屏（`"split_h"`）**：左屏痛点（可配 `"left_desat": 0.45` 冷灰推杯嫌弃）+ 4px 纯白中线 + 右屏爽点（暖亮抱杯吸饮大笑），主体稳居安全区且完美避开顶部 405px 大字幕。
- **同镜二段跳切放大（Punch-in Jump Cut）**：配料表、赠品杯等核心卖点拆成相邻两镜（`xfade: 0.0`），前半 `zoom: 1.0`，关键词瞬间切 `zoom: 1.26~1.32` 怼脸敲黑板。
- **多样转场混搭**：常规衔接用 `0.12~0.15s` `fade` 保持丝滑；福利换挡穿插 `smoothleft` / `wipeleft`；痛点转爽点与同镜跳切放大处用 `xfade: 0.0` 干脆硬切。
- **镜头平滑防抖（`"stabilize": true`）**：对手持晃动素材开启内置 vidstab 算法，平滑如云台。

### 2. 居中裁切 `(crop_x, crop_y)` 映射
素材等比缩放至 `1220×2168` 后裁取 `1080×1920`：
- `crop_x`（0~140）：默认 `70`（正中）；主体偏右填 `130~140` 拉回视觉中心，避开右侧交互栏。
- `crop_y`（0~248）：默认 `95~115`；上方动作或宝宝额头填 `0~30` 避开顶部 `76px` 大字幕。

---

## 第三步：填写 `job_spec.json` 并渲染

```json
{
  "src_dir": "<WORKSPACE_DIR>/demo_batch",
  "durs_json": "<_work_naming>/durs.json",
  "audio_wav": "<_work_cut>/audio_tight.wav",
  "total_dur": 30.86,
  "out_mp4": "<WORKSPACE_DIR>/demo_batch/成片/demo_batch_示例食品_孩子换口味_丝滑版.mp4",
  "audit_jpg": "<_work_cut>/audit_demo_batch_孩子换口味_丝滑版.jpg",
  "variant": "D",
  "fps": 60,
  "encoder": "nvenc",
  "crf": 21,
  "font": "Source Han Sans CN Heavy",
  "fontsize": 76,
  "uniform_fontsize": true,
  "sub_outline": 2.8,
  "margin_v": 405,
  "popups": [
    {"img": "popup_award.jpg", "start": 2.82, "dur": 1.05, "width": 660, "max_h": 820, "y": 530},
    {"img": "popup_origin.jpg", "start": 17.22, "dur": 1.15, "width": 680, "max_h": 820, "y": 530},
    {"img": "popup_factory.jpg", "start": 21.10, "dur": 1.15, "width": 700, "max_h": 820, "y": 530}
  ],
  "subs": [
    [0.0, 0.66, "{\\c&H0000E6FF&}先别滑走"],
    [0.74, 2.14, "这款示例食品{\\c&H0000E6FF&}返场{\\c&H00FFFFFF&}了"]
  ],
  "shots": [
    {"file": "36_示例酱体拉丝滴落_IMG_3236.MOV", "ss": 9.7, "dur": 2.6, "speed": 0.78, "motion": "push", "xfade": 0.0, "crop_x": 70, "crop_y": 75},
    {"file": "18_多条挤入杯+冲水_IMG_3218.MOV", "ss": 11.6, "dur": 1.7, "speed_ramp": [{"dur": 0.5, "speed": 1.45}, {"dur": 0.5, "speed": 1.05}, {"dur": 0.7, "speed": 0.8}], "xfade": 0.0, "crop_x": 70, "crop_y": 95},
    {"file": "小女孩嫌弃喝水.mp4", "ss": 1.6, "dur": 2.8, "speed": 1.0, "left_desat": 0.45, "crop_x": 60, "crop_y": 45, "split_h": {"file": "小女孩爱喝水.mp4", "ss": 1.7, "speed": 1.0, "crop_x": 70, "crop_y": 45}, "xfade": 0.12, "xfade_type": "fade"},
    {"file": "57_桶阵+杯_全景4_IMG_3257.MOV", "ss": 1.2, "dur": 2.1, "speed": 1.05, "motion": "pull", "xfade": 0.14, "xfade_type": "smoothleft", "crop_x": 70, "crop_y": 105}
  ]
}
```

> **2026-11-21 管线 v2.1 升级**：
> - **画面与声音纯净合规铁律（最高红线）**：
>   1. **严禁配 BGM**：口播成片**不要加任何 BGM（背景音乐）**，保持 100% 纯净原生人声口播（仅按需混入极短动作拟音或图片弹出音 `音频文件/弹出.mp3`）！
>   2. **严禁加违规促销贴纸与箭头**：**严禁添加任何自制促销胶囊标签（如“0添加”“返场两桶”等违规词）及结尾引导箭头**（仅直播间引流短视频按需使用 `live_arrow`）；仅允许在口播对应节点通过 `"popups"` 弹出合规白名单实拍/奖项圆角卡片（单次 `1.0s~1.15s`）。
> - **「Q弹圆角悬浮图片卡 + 弹出音效」与文案埋点规范**：
>   - `popups` 支持圆角白边+立体投影+阻尼弹簧 Q 弹入场（`y: 530` 居中偏下，避开顶部 405px 字幕与右侧交互栏），弹出首帧同步通过 `mix_sfx.py` 混入 `<WORKSPACE_DIR>/音频文件/弹出.mp3`（`onset` 与 `start` 对齐，`volume: 1.35`）。
>   - **合规白名单图片（demo_batch_selected，仅限用这 3 张）**：
>     1. `popup_award.jpg`（iSEE 全球食品创新奖 2024 百强）↔ 文案埋点：**“拿过全球食品创新百强奖的示例食品A”**
>     2. `popup_origin.jpg`（只用当季鲜果·拒绝次果）↔ 文案埋点：**“只挑树上熟的优质鲜果，坚决不用次果，配料表除了鲜果啥也没有”**
>     3. `popup_factory.jpg`（两大产区鲜果+12道高压水洗+绿条自动化灌装线）↔ 文案埋点：**“大厂12道高压水帘清洗、自动化锁鲜灌装的独立小条”**
>     - *黑名单禁碰*：`bad_medical_claim.jpg`（含“润肺止咳”医疗功效+“行业开创者”极限词）、`bad_zero_sugar.jpg`（含“0添糖”）、`bad_zero_additive.jpg`（含“坚持无添加”）、`bad_unverified_claim.jpg`（含“不额外添加/清润一桶”）。
> - **多手法丝滑引擎（v2.2）**：支持 `"speed_ramp"` 三段平缓曲线变速、`"motion"` 多向运镜（`push`/`pull`/`crash_zoom`/`pan_left`/`pan_right`）、`"split_h"` 左右冷暖对比分屏（含 `"left_desat"`）、`"desat"` 单镜痛点降饱和、`"variant": "G"`（糖果/高光泽食品专属预设+手部去暖）与单镜 `"color_filter"`（室内偏黄人像独立去黄）。严守 **24fps/30fps 素材禁慢放（`speed >= 1.0`）**、**配料表全片最多只留 1 个 `1.2s~1.7s` 证据快闪** 与 **每条必先跑 `--draft` 小视频听声看片自检（严禁跳步）** 铁律。
> - **强对齐零误差**：`tighten_audio.py` 先掐完气口产出最终 `audio_tight.wav`，再直接对 `audio_tight.wav` 跑阿里 FunASR (`SenseVoiceSmall` + 毫秒级强对齐)，0 换算漂移。
> - `"font"` 真正生效（默认 `Source Han Sans CN Heavy`）；开启 `"uniform_fontsize": true` 锁死统一字号，可选 `"sub_pop": true` 加 80ms 弹性微入场。
> - `"cover_time"` 在烧录字幕前自动导出无字幕干净封面底帧 `*_clean_frame.jpg`，`make_cover.py` 自动识别并渲染高反差 `capsule` 胶囊封面。
> - `"xfade_type"` 支持 `fade` / `smoothleft` / `wipeleft` / `dissolve`；`"hflip": true` 支持无文字镜头镜像；`"anti_dup": {"pitch_semitones": 0.25, "grain": 3}` 支持矩阵防判重；`"maxrate"` 默认 `"16M"`；渲染完自动清理临时散帧与 `.trf`。

### 单条极速草稿审片（方案 B v2 默认先跑：360×640 @15fps ~2MB，多模态直接看片听声排雷）：
```powershell
python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\render_viral.py" --spec "<_work_cut>\job_spec.json" --draft
```
> 用 `read_file` 直接看生成的 `*_draft.mp4` 揪出所有空桌起手、甩入虚焦、动作来回拉扯、卡点偏差，改净 `job_spec.json` 后再跑下面一次满血终版渲染！

### 单条满血终版渲染（1080×1920 @60fps）：
```powershell
python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\render_viral.py" --spec "<_work_cut>\job_spec.json"
```

### 批量渲染（一键出全天版本 + 自动封面 + 安全区 QA + 台账 + 归档）：
```powershell
python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\batch_render.py" --batch_dir "<WORKSPACE_DIR>\<批次>" --pattern "job_spec_*.json"
```

### 贴片音效混合（可选）：
```powershell
python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\mix_sfx.py" --tight_wav "<_work_cut>\audio_tight.wav" --sfx_map "<_work_cut>\sfx_map.json" --out "<_work_cut>\audio_mix.wav"
```

---

## 第四步：多版本去重与质检交付

- **多版本去重指标**：第 2 版起，跨版本完全复用镜头 ≤ 20%。
- **QA 抽查（含抖音 UI 安全区框线 + 黑帧/静音异常检测）**：
  ```powershell
  python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\qa_summary.py" --input_dir "<成片目录>" --sheet_dir "<_work_cut>\qa" --safe_zone --check_anomalies
  ```
- 查看 `audit_jpg` 与安全区拼图确认：无静止假动作、主体居中无遮挡、无黑帧/长静音，最后向用户交付成片路径及核心指标。

---

## 第五步：配套爆款封面图制作（AI 无损直出为主 + 代码胶囊兜底）

每条成片渲染完成后，必须配套生成一张正中 65% 安全区高点击率无损 `.png` 封面图：

- **默认选帧与直出死红线（2026-12-19 固化）**：
  1. **文字原生直出**：封面大字默认必须由 `gen_ai_cover.py` 生图工具随画面原生直出，严禁轻易降级 `make_cover.py` 代码贴字；
  2. **人物 + 产品同框**：必须优先从成片/AI视频库选取「冬装人物（萌娃/亲子情绪笑颜）+ 真实产品包装/实物同框」的清晰无字幕帧作为 `--ref`，并在 `--scene` 逐字锁死包装品牌/品名/角标文字，严禁默认拿纯产品静态图当封面；
  3. **上下留白防裁（正中 60%~65% 安全区）**：抖音主页会裁掉顶部和底部边缘，**文字严禁放在最顶上或最底下！顶部与底部各留足约 15%~20% 背景缓冲，确保人物完整头顶、笑容、产品与包装文字、以及两行强标题党大字全部放在画面正中间，头不裁、字不裁、不遮眼**，必过 `lint_spec.py` 违禁词检查。

1. **主力管线（`gen_ai_cover.py` · OpenAI-compatible Image API 无损 PNG 直出）**：
```powershell
python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\gen_ai_cover.py" `
  --title1 "强冲突/反常识主标题！" `
  --title2 "痛点/卖点副标题" `
  --scene "保持参考图中主体与包装100%真实一致，严格正中65%安全区构图" `
  --ref "<*_clean_frame.jpg>" `
  --out "<成片同目录_封面.png>"
```
2. **零造假兜底（`make_cover.py` · 仅当 AI 改坏包装文字/Logo 或 API 不可用时降级使用）**：
```powershell
python "<WORKSPACE_DIR>\.agents\skills\viral-edit-kit\scripts\make_cover.py" `
  --video "<成片MP4路径>" `
  --time 1.2 `
  --line1 "主标题！" `
  --line2 "副标题" `
  --style capsule
```

- **双风格可选**：`--style capsule`（默认高转化款：第一行超大红字白边 + 第二行明黄粗白边胶囊底条，主次极强）；`--style classic`（传统双行纯红字白边）。
- **防溢边自动缩放**：文字超宽自动微缩字号，绝不裁切左右边缘。
- **高点击率选帧画像**：
  1. **情绪价值王（首选）**：宝宝捧杯大口喝水 / 喝完灿烂大笑（真实解决痛点，转化信任感最高）；
  2. **痛点共鸣款**：宝宝蹙眉推杯抗拒喝白水（直击宝妈心塞日常，引发同理心）；
  3. **微距食欲款**：琥珀示例食品浓郁拉丝滴落（视觉奇观，真材实料）。
- **自动归档**：加 `--sync_archive` 自动将封面同步至 `已剪好的\`。
