# -*- coding: utf-8 -*-
"""
env_utils.py — 课件配音视频 · 跨平台环境探测与路径解析

设计原则：所有路径以「项目目录（默认当前工作目录）」为基准，不写死任何机器专属路径，
技能包拷到任意电脑 / 任意账号都能直接用。

项目目录标准结构：
    <项目>/
      ├─ <stem>.pptx              源 PPT（输入，自动探测）
      ├─ narration.txt            逐页讲稿（输入，可用 split_script.py 自动生成）
      ├─ slides/slide_NN.png      每页画面 1920×1080（含底部字幕带）
      ├─ build/<stem>.pdf         PPT→PDF 中间产物
      ├─ build/pptx_text.txt      PPT 原文提取（写稿对照基准）
      ├─ build/audio/slide_NN.mp3 配音 + .hash + durations.json
      ├─ build/subtitles/slide_NN.ass  词级字幕
      ├─ build/seg_NN.mp4         分段中间视频
      └─ <stem>_配音版.mp4         最终成品
"""
import os
import shutil
import glob


def _which(cmd):
    return shutil.which(cmd)


# ─────────────────────────────────────────
#  技能自带解释器（setup_env.py 建的 venv）
# ─────────────────────────────────────────
def skill_venv_python():
    """返回技能包 _venv 的解释器路径；不存在则返回 None。"""
    pkg = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    p = os.path.join(pkg, "_venv", "Scripts", "python.exe") if os.name == "nt" \
        else os.path.join(pkg, "_venv", "bin", "python")
    return p if os.path.exists(p) else None


# ─────────────────────────────────────────
#  ffmpeg / ffprobe 探测
# ─────────────────────────────────────────
def _probe_binary(name):
    """按 PATH → 常见安装位置 → winget 包目录 的顺序找可执行文件。"""
    p = _which(name)
    if p:
        return p
    exe = name + ".exe" if os.name == "nt" else name
    candidates = [
        rf"C:\Program Files\FFmpeg\bin\{exe}",
        rf"C:\ffmpeg\bin\{exe}",
        os.path.expandvars(rf"%LOCALAPPDATA%\Microsoft\WinGet\Links\{name}.exe"),
        f"/usr/bin/{name}",
        f"/usr/local/bin/{name}",
        f"/opt/homebrew/bin/{name}",
        f"/opt/ffmpeg/bin/{name}",
    ]
    # winget 安装的包路径带随机后缀，需要扫一遍
    base = os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages")
    if base and os.path.isdir(base):
        candidates = glob.glob(os.path.join(base, "Gyan.FFmpeg*", "*", "bin", exe)) + candidates
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return name  # 兜底：指望 shell 能在 PATH 找到


def find_ffmpeg():
    return _probe_binary("ffmpeg")


def find_ffprobe():
    return _probe_binary("ffprobe")


def check_binary(path):
    """确认可执行文件真能跑起来。

    为什么需要这一步：刚用 winget 装完时，当前 shell 的 PATH 是启动时的快照，
    shutil.which 会返回 None 而误判「没装」。反过来，PATH 里留着已删除的旧路径时
    which 又会返回一个跑不起来的路径。跑一次 -version 最可靠。
    """
    import subprocess
    try:
        r = subprocess.run([path, "-version"], capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


# ─────────────────────────────────────────
#  LibreOffice (soffice) 探测 —— 负责 PPT→PDF
# ─────────────────────────────────────────
def find_soffice():
    p = _which("soffice")
    if p:
        return p
    candidates = [
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.exe",
        "/Applications/LibreOffice.app/Contents/MacOS/soffice",
        "/usr/bin/soffice",
        "/usr/local/bin/soffice",
        "/opt/libreoffice/program/soffice",
        "/snap/bin/libreoffice",
    ]
    for c in candidates:
        if c and os.path.exists(c):
            return c
    return None


# ─────────────────────────────────────────
#  项目目录内文件定位
# ─────────────────────────────────────────
def find_pptx(base):
    """在项目目录找 .pptx（忽略 PowerPoint 的 ~$ 临时锁文件）。"""
    ps = sorted(glob.glob(os.path.join(base, "*.pptx")))
    ps = [p for p in ps if not os.path.basename(p).startswith("~$")]
    return ps[0] if ps else None


def project_paths(base=None):
    """返回项目内所有标准路径。base 默认 = 当前工作目录。"""
    if base is None:
        base = os.getcwd()
    base = os.path.abspath(base)
    pptx = find_pptx(base)
    stem = os.path.splitext(os.path.basename(pptx))[0] if pptx else "source"
    return {
        "base": base,
        "pptx": pptx,
        "stem": stem,
        "narration": os.path.join(base, "narration.txt"),
        "pdf": os.path.join(base, "build", stem + ".pdf"),
        "pptx_text": os.path.join(base, "build", "pptx_text.txt"),
        "build": os.path.join(base, "build"),
        "audio": os.path.join(base, "build", "audio"),
        "subtitles": os.path.join(base, "build", "subtitles"),
        "slides": os.path.join(base, "slides"),
        "out_mp4": os.path.join(base, stem + "_配音版.mp4"),
    }


def slide_count(pp):
    """已渲染的页数（slides/slide_NN.png 数量）。渲染前返回 0。"""
    return len(glob.glob(os.path.join(pp["slides"], "slide_*.png")))


if __name__ == "__main__":
    pp = project_paths()
    print("项目路径解析：")
    for k, v in pp.items():
        print(f"  {k:12s}: {v}")
    print(f"\n已渲染页数: {slide_count(pp)}")
    print("\n外部工具探测：")
    for name, fn in [("ffmpeg", find_ffmpeg), ("ffprobe", find_ffprobe)]:
        p = fn()
        print(f"  {name:8s}: {p}  {'✅ 可运行' if check_binary(p) else '❌ 不可运行'}")
    s = find_soffice()
    print(f"  soffice : {s if s else '未找到（将回退到 PowerPoint COM）'}")
    v = skill_venv_python()
    print(f"  venv    : {v if v else '未创建（先跑 setup_env.py）'}")
