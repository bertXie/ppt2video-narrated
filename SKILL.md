---
name: ppt-narration-video
title: 课件配音视频 · PPT 转讲解视频
description: >-
  把一套 PPT（+ 可选发言稿）做成「每页配真人语音讲解、带烧录字幕、纯人声无 BGM」的
  1920×1080 MP4。中英双语自适应（中文云希 / 英文 Andrew，字幕按语种切分、英文补空格回填标点）。
  支持从发言稿 docx 自动按页切分成讲稿，含逐页渲染、词级字幕对齐、concat filter 合成、
  切镜验证与成品验收。内置全部实战踩坑经验：字幕带三版演进、英文单词粘连、原稿超出页边等。
  当用户说"把这份 PPT 做成视频""PPT 配音讲解""课件配音出片""给 PPT 加旁白"时使用。
read_when:
  - 用户要求把 PPT / 课件 / 汇报材料转成带配音和字幕的视频
  - 用户提供 .pptx + 发言稿（docx/txt）要做讲解视频
  - 用户要求改已有配音视频的讲稿、音色、字幕
---

# 课件配音视频

一套 PPT + 一份逐页讲稿 → 一条能直接发出去的讲解视频。

**成品铁律**

| 项目 | 规格 |
|---|---|
| 分辨率 / 帧率 | 1920×1080，25 fps |
| 视频 / 音频编码 | H.264 (libx264) yuv420p 3M / AAC 192k |
| 画面 | 每页 PPT 等比缩放，底部预留 80px 字幕带，正文零裁切 |
| 配音 | 纯人声，**无背景音乐** |
| 字幕 | 烧录，词级对齐，4px 黑描边，只落在字幕带内 |
| 首帧 | 必须是 PPT 首页（非黑），否则发出去缩略图是黑屏 |

---

## 一、跑之前先看这里

**环境（新机器只需一次）**

```bash
python setup_env.py          # 建 _venv + 装依赖 + 探测工具
```

依赖默认走清华镜像，不通会自动回退官方源。跑完会打印外部工具状态和后续命令。
之后所有脚本都用 `_venv` 的解释器跑。下面用 `PY` 指代：

```
Windows : %USERPROFILE%\.workbuddy\skills\ppt-narration-video\_venv\Scripts\python.exe
macOS/Linux : ~/.workbuddy/skills/ppt-narration-video/_venv/bin/python
```

**每个项目一个独立目录**，脚本都按「当前工作目录」找文件：

```
<项目>/
  ├─ 我的课件.pptx          ← 源 PPT
  ├─ 发言稿.docx            ← 可选，有就省事
  ├─ narration.txt          ← 逐页讲稿（最终输入）
  ├─ slides/                ← 自动生成
  └─ build/                 ← 自动生成
```

---

## 二、标准流程（8 步）

| 步 | 做什么 | 命令 |
|---|---|---|
| 1 | PPT → PDF | `PY scripts/ppt2pdf.py` |
| 2 | PDF → 每页 PNG | `PY scripts/render_slides.py` |
| 3 | 提取 PPT 原文（写稿基准） | `PY scripts/extract_pptx_text.py` |
| 4 | 发言稿 → 逐页讲稿 | `PY scripts/split_script.py 发言稿.docx` |
| 5 | 讲稿 → 配音 + 字幕 | `PY scripts/generate_audio.py` |
| 6 | 合成 MP4 | `PY scripts/assemble_fix.py` |
| 7 | 切镜验证（必须 N/N OK） | `PY scripts/verify_fast.py` |
| 8 | 成品验收 | `PY scripts/check_delivery.py` |

第 4 步是**有条件跳过**的：用户没给发言稿，就得自己按 `extract_pptx_text.py` 的输出写 `narration.txt`。

**关键顺序**：先跑 1、2 再跑 4。`split_script.py` 会拿讲稿页数和 `slides/` 里的 PNG 数量比对，渲染完才能核对页数——这是拦下"讲稿漏一页"的唯一机会。

---

## 三、讲稿格式（严格，不容商量）

```
[1]
第一页的讲稿，写成一整段。

[2]
第二页的讲稿。

[11]
第十一页。
```

- `[N]` 后**必须换行**再写正文，段与段之间空一行。
- 数字 = 幻灯片页码，对应 `slide_11.png` 和 `slide_11.mp3`。
- 写成 `[01]`、`第1页`、`一、` 都会解析失败。
- 页码必须 **1..N 连续**。`generate_audio.py` 会硬校验，缺页直接报错退出——因为漏一页不会报错，只会让那页静音几十秒，而切镜验证照样全绿（画面是对的，只是没声）。

**发言稿分节符**：`split_script.py` 自动识别这些写法，不用手改稿子：

```
Slide 3 — 标题     Slide 3 - 标题     Slide 3: 标题
## Slide 3         第3页 / 第 3 页    [3] 独占一行
3. 标题           （仅在正文几乎全是这种行时才启用，避免把列表编号当分页）
```

判据是「编号从 1 开始且严格递增」，光匹配上不算数——正文里的编号骗不过这条。

**写稿规矩**：围绕 PPT 原文展开，可拓展但**不能丢点**（PPT 列 4 点就讲全 4 点）；同一要点不重复展开；写完用 grep 关键术语回查一遍。

---

## 四、中英双语：音色和字幕必须分开处理

**音色不能混用。** 英文稿配中文音色，效果等同拿拼音念莎士比亚。

```bash
# 英文
export PV_VOICE=en-US-AndrewNeural
export PV_FONT=Arial

# 中文（默认值，可不设）
# PV_VOICE=zh-CN-YunxiNeural   PV_FONT="Microsoft YaHei"
```

可选音色：`en-US-AndrewNeural`（沉稳男声）、`en-GB-RyanNeural`（英音）、`en-US-AvaNeural`（女声）、`zh-CN-YunxiNeural`（中文磁性男声）、`zh-CN-XiaoxiaoNeural`（中文女声）。

**字幕逻辑按语种自动切换**（`_is_cjk()` 判定），中文行为与原始版本完全一致：

| | 中文 | 英文 |
|---|---|---|
| 字号 / 距底 | 48 / 16px | 44 / 24px |
| 切块阈值 | 11 字遇停顿 或 26 字强制 | 34 字符遇停顿 或 46 字符强制 |
| 词间空格 | 不加 | **必须补** |
| 标点 | 原文自带 | **从原文回填**（WordBoundary 不含标点） |
| 折行 | 允许 | **不折行**（80px 带塞不下两行） |

英文这三条是血泪换来的，详见 `references/PITFALLS.md`。第一版做出来是 `multi-return-periodextremeenvironmental` 这种一坨。

### 其他拉丁语系（法 / 德 / 西 / 葡 / 意）

`_is_cjk()` 返回 False，自动走英文那套参数，**不用改代码**。但要额外注意两点：

```bash
# 法语
export PV_VOICE=fr-FR-YvesNeural     # 法国男声；女声 fr-FR-YvetteNeural
export PV_FONT=Arial                  # Arial 覆盖 é è à ç œ 全字符
```

1. **标点回填对重音字符敏感**。归一化两侧规则必须一致，否则 `représentent` 匹配不上原文，
   整条字幕退回无标点的裸词边界。这个问题在英文上永远不显形，详见 PITFALLS 2.2b。
2. **数字不必迁就 TTS**。实测 `2 100` 与 `2100`、`35 %` 与 `35 pour cent` 合成音频时长完全相同，
   edge-tts 会自行归一化。所以放心用规范排版（千分位空格、百分号前空格），字幕更好读。

法语稿天然比英文长 20~25%：同一份 22 页汇报，英文 12 分 16 秒，法文 13 分 11 秒（语速 +0%）。
排期时按词数 × 1.25 估时长更准。

---

## 五、验收（第 8 步必须跑）

`check_delivery.py` 一次查完 6 项并给 PASS/WARN：

1. 流参数 1920×1080 / 25fps / H.264 / AAC，无 `attached_pic` 封面流
2. 时长 vs 各段配音之和，漂移 < 0.5s
3. 音频非静音（mean > -45 dB）
4. 首帧亮度 ≥ 16（不是黑屏缩略图）
5. 字幕条数 / 最长字符 / 超宽告警（>90 字符会顶到画面边缘）
6. 抽 3 帧到 `build/check_*s.png` 供人眼确认

**抽帧必须自己看。** 机器查不出"字幕压住了正文""表格最后一行不见了""底部拖出一条灰杠"——这三类问题只能靠眼睛。用 ViewImage 看抽出来的帧。

**交付话术**：给文件名、大小、时长、修改时间；如果原稿本身有缺陷（见第六节），必须主动说明，别让用户以为是视频做坏了。

---

## 六、必须知道的三类问题

### 1. 字幕带填充：三版演进，别走回头路

`render_slides.py` 底部 80px 要填成干净字幕带。填法踩过三次坑：

- **v1** 整条刷底色 → 正文/表格顶到页边时末行被**直接抹掉**（实测吃掉甘特表最后一行、预算表注释）
- **v2** 逐列延续页面末行 → 底边压着文字时被向下拖成**灰色涂抹块**
- **v3（现行）** 按**页面左侧 12px 竖条**判断页面类型：
  - 左边距通体纯白 = 文档页 → 纯主背景色 + 16px 受限过渡
  - 否则 = 照片页 / 渐变章节页 → 逐列颜色剖面（中值滤波 k=21）纵向铺满

判据选左侧而非底边，是因为底边常压着表格线、正文末行甚至图片投影。用"底部 40 行主色占比"也试过，会被图片投影骗（投影拉低占比 → 误判成照片页 → 投影被拖成灰块）。

### 2. 原稿超出页边（渲染救不了）

真实商务 PPT 经常有表格/图形顶出幻灯片边界。PowerPoint 导出 PDF 时就已经裁掉了，**像素里根本没有**，任何渲染手段都无法恢复。

诊断方法（一行）：

```python
import fitz
d = fitz.open("build/<stem>.pdf")
for i, pg in enumerate(d, 1):
    over = [dr["rect"].y1 for dr in pg.get_drawings() if dr["rect"].y1 > pg.rect.height + 0.5]
    if over:
        print(f"页 {i}: 超出页底 {max(over) - pg.rect.height:.1f}pt")
```

发现了就**如实告诉用户**：这是源 PPT 的问题，要修只能改稿（把表格上移或压矮）。别自己扛。

### 3. ffmpeg 装完却"找不到"

`winget install Gyan.FFmpeg` 成功后，当前终端仍报找不到——**不是没装上**，是 PATH 是终端启动时的快照。重开终端即可。`env_utils.check_binary()` 会直接跑一次 `-version` 验证，不靠 `which` 猜。

下载大文件走国内镜像：`registry.npmmirror.com` 实测比 GitHub 快 500 倍。

---

## 七、常用变体

```bash
PY scripts/generate_audio.py --force        # 改了讲稿，强制全量重配
PY scripts/generate_audio.py --no-sub       # 出无字幕版
PY scripts/split_script.py 稿.docx --dry-run   # 只看切分报告不写文件
PY scripts/check_delivery.py --frames 6     # 多抽几帧
```

**只改某一页**：直接改 `narration.txt` 里那一段，重跑 `generate_audio.py`（哈希缓存会自动只重配改动的段），再 `assemble_fix.py`。不用 `--force`，那会把 20 段全重配一遍。

---

## 八、文件说明

| 文件 | 作用 |
|---|---|
| `scripts/ppt2pdf.py` | PPT→PDF，soffice 优先，无则走 PowerPoint COM（原厂渲染更保真） |
| `scripts/render_slides.py` | PDF→PNG 1920×1080，v3 字幕带策略 |
| `scripts/extract_pptx_text.py` | 抽 PPT 原文+表格，写稿对照基准 |
| `scripts/split_script.py` | 发言稿→`[N]` 逐页讲稿，自动识别分节符+核对页数 |
| `scripts/generate_audio.py` | edge-tts 配音 + 词级 ASS 字幕，中英自适应，哈希缓存 |
| `scripts/assemble_fix.py` | concat filter 合成 + 首帧非黑前置校验 + 烧录字幕 |
| `scripts/verify_fast.py` | 切镜验证（逐段首帧差异，目标 N/N OK） |
| `scripts/check_delivery.py` | 成品验收 6 项 + 抽帧留证 |
| `scripts/env_utils.py` | 路径解析与工具探测 |
| `references/PITFALLS.md` | 全部踩坑记录，出问题先翻它 |
