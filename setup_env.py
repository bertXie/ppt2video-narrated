# -*- coding: utf-8 -*-
"""
setup_env.py — 课件配音视频 · 环境自检与依赖安装（一次性）

在新电脑 / 新账号上先跑它：
    python setup_env.py

它会：
  1. 检查 Python >= 3.10
  2. 在技能包内建虚拟环境 <技能包>/_venv（随包走，不污染系统 Python）
  3. 安装依赖：edge-tts python-pptx python-docx PyMuPDF numpy Pillow pywin32
     （默认走清华镜像；网络通畅可加 --no-mirror 用官方源）
  4. 探测 ffmpeg / ffprobe / soffice / PowerPoint，缺失时给对应系统的安装命令
  5. 打印后续要用的解释器路径与执行命令

普通用户用系统 Python 跑本脚本即可，它负责把一切准备好。
"""
import os
import sys
import shutil
import argparse
import subprocess

PKG = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(PKG, "_venv")

DEPS = ["edge-tts", "python-pptx", "python-docx", "PyMuPDF", "numpy", "Pillow"]
if os.name == "nt":
    DEPS.append("pywin32")     # PowerPoint COM 转 PDF 需要

MIRROR = "https://pypi.tuna.tsinghua.edu.cn/simple"

sys.path.insert(0, os.path.join(PKG, "scripts"))
from env_utils import find_ffmpeg, find_ffprobe, find_soffice, check_binary  # noqa: E402


def banner(t):
    print("\n" + "=" * 62)
    print(t)
    print("=" * 62)


def find_powerpoint():
    """探测本机 PowerPoint（COM 通道用）。"""
    if os.name != "nt":
        return None
    cands = [
        r"C:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
        r"C:\Program Files (x86)\Microsoft Office\root\Office16\POWERPNT.EXE",
        r"D:\Program Files\Microsoft Office\root\Office16\POWERPNT.EXE",
    ]
    for c in cands:
        if os.path.exists(c):
            return c
    return None


def pip_install(py, pkgs, use_mirror=True):
    """装一组包：先试镜像，失败自动回退官方源。返回 (成功?, 用的源, 报错尾巴)。"""
    sources = []
    if use_mirror:
        sources.append(("清华镜像", ["-i", MIRROR]))
    sources.append(("官方源", []))
    err = ""
    for label, extra in sources:
        r = subprocess.run([py, "-m", "pip", "install", "-q"] + pkgs + extra,
                           capture_output=True, text=True)
        if r.returncode == 0:
            return True, label, ""
        err = (r.stderr or "").strip()[-300:]
        print(f"     {label} 失败，换下一个源…")
    return False, "", err


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-mirror", action="store_true", help="直接用 PyPI 官方源，不试镜像")
    ap.add_argument("--skip-install", action="store_true", help="只做自检，不装依赖")
    args = ap.parse_args()

    banner("课件配音视频 · 环境自检 / 依赖安装")
    print(f"技能包目录: {PKG}")
    print(f"当前 Python: {sys.version.splitlines()[0]}")

    if sys.version_info < (3, 10):
        print("\n❌ 需要 Python >= 3.10：https://www.python.org/downloads/")
        sys.exit(1)
    print("✅ Python 版本满足要求")

    venv_py = os.path.join(VENV, "Scripts", "python.exe") if os.name == "nt" \
        else os.path.join(VENV, "bin", "python")

    if not args.skip_install:
        if os.path.exists(venv_py):
            print(f"\n✅ 已存在虚拟环境: {VENV}")
        else:
            print(f"\n→ 创建虚拟环境: {VENV}")
            subprocess.run([sys.executable, "-m", "venv", VENV], check=True)
            print("✅ 虚拟环境创建完成")

        banner("安装 Python 依赖")
        print(f"待装: {', '.join(DEPS)}")
        print("先试镜像源，不通会自动回退官方源\n")

        pip_install(venv_py, ["--upgrade", "pip"], not args.no_mirror)

        ok, src, err = pip_install(venv_py, DEPS, not args.no_mirror)
        if ok:
            print(f"✅ 依赖安装完成（源: {src}）")
        else:
            # 整批失败通常是某一个包的问题，逐个装定位到具体是哪个
            print("整批安装失败，逐个排查…\n")
            failed = []
            for dep in DEPS:
                print(f"→ {dep} ...", end=" ", flush=True)
                ok1, src1, _ = pip_install(venv_py, [dep], not args.no_mirror)
                print("✅" if ok1 else "❌")
                if not ok1:
                    failed.append(dep)
            if failed:
                print(f"\n❌ 以下依赖装不上: {', '.join(failed)}")
                print("   多半是网络问题。试试：")
                print(f"     \"{venv_py}\" -m pip install {' '.join(failed)} --index-url https://pypi.org/simple")
                sys.exit(1)
            print("✅ 依赖安装完成（逐个安装）")


    # 依赖自检
    banner("依赖自检")
    checks = [
        ("edge-tts", "import edge_tts"),
        ("python-pptx", "import pptx"),
        ("python-docx", "import docx"),
        ("PyMuPDF", "import fitz"),
        ("numpy", "import numpy"),
        ("Pillow", "from PIL import Image"),
    ]
    if os.name == "nt":
        checks.append(("pywin32", "import win32com.client"))
    ok_all = True
    for name, code in checks:
        r = subprocess.run([venv_py, "-c", code], capture_output=True)
        ok = r.returncode == 0
        ok_all &= ok
        print(f"  {'✅' if ok else '❌'} {name}")
    if not ok_all:
        print("\n有依赖缺失，重跑 setup_env.py 修复。")

    # 外部工具
    banner("外部工具探测")
    ffmpeg, ffprobe = find_ffmpeg(), find_ffprobe()
    ff_ok, fp_ok = check_binary(ffmpeg), check_binary(ffprobe)
    soffice = find_soffice()
    ppt = find_powerpoint()

    print(f"  {'✅' if ff_ok else '❌'} ffmpeg   : {ffmpeg}")
    print(f"  {'✅' if fp_ok else '❌'} ffprobe  : {ffprobe}")
    print(f"  {'✅' if soffice else '·'} soffice  : {soffice or '未安装（有 PowerPoint 可走 COM）'}")
    print(f"  {'✅' if ppt else '·'} PowerPoint: {ppt or '未检测到'}")

    if not ff_ok:
        print("\n【需要安装 ffmpeg】合成 MP4、烧录字幕全靠它：")
        print("  Windows : winget install Gyan.FFmpeg")
        print("            （装完若当前终端仍找不到，重开终端——PATH 是启动时的快照）")
        print("  macOS   : brew install ffmpeg")
        print("  Linux   : sudo apt install ffmpeg")

    if not soffice and not ppt:
        print("\n【PPT→PDF 没有可用通道】二者至少装一个：")
        print("  LibreOffice : winget install LibreOffice.LibreOffice  /  brew install --cask libreoffice")
        print("  PowerPoint  : 安装 Office 即可（需 pywin32）")

    # 收尾
    banner("完成！后续运行脚本请用这个解释器")
    print(f"  {venv_py}\n")
    print("典型用法（在『项目目录』下执行）：")
    for s in ["ppt2pdf.py", "render_slides.py", "extract_pptx_text.py",
              "split_script.py 发言稿.docx", "generate_audio.py",
              "assemble_fix.py", "verify_fast.py", "check_delivery.py"]:
        print(f"  \"{venv_py}\" \"{os.path.join(PKG, 'scripts', s.split()[0])}\" {' '.join(s.split()[1:])}")

    if not ff_ok or not ok_all:
        sys.exit(1)


if __name__ == "__main__":
    main()
