# -*- coding: utf-8 -*-
"""
ppt2pdf.py — 课件配音视频 · PPT → PDF（双通道自动选择）

优先级：
  1) LibreOffice (soffice)：已安装则用它，跨平台通用
  2) Windows + Microsoft PowerPoint：走 COM 接口（pywin32）

  PowerPoint COM 是原厂渲染，字体/版式保真度通常优于 LibreOffice；
  本机没装 LibreOffice 时不必强装 400MB，走 COM 反而效果更好。

用法（在项目目录下运行）：
    python ppt2pdf.py                 # 自动找项目目录第一个 .pptx
    python ppt2pdf.py 我的课件.pptx    # 指定文件

产物：build/<stem>.pdf —— 与 soffice --convert-to pdf 的输出位置一致，
      后续 render_slides.py 无需任何改动。
依赖：pywin32（仅 Windows COM 通道需要）
"""
import os
import sys
import subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from env_utils import project_paths, find_soffice  # noqa: E402


def via_soffice(soffice, pptx, outdir):
    print(f"[soffice] {soffice}")
    cmd = [soffice, "--headless", "--convert-to", "pdf", "--outdir", outdir, pptx]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=600)
    if r.stdout.strip():
        print(r.stdout.strip())
    if r.stderr.strip():
        print(r.stderr.strip(), file=sys.stderr)
    return r.returncode == 0


def via_powerpoint(pptx, pdf_path):
    """用 PowerPoint COM 转 PDF。ppSaveAsPDF = 32。"""
    try:
        import win32com.client  # noqa: F401
    except ImportError:
        print("❌ 缺少 pywin32，请先： pip install pywin32")
        return False

    import win32com.client
    import pythoncom

    pptx = os.path.abspath(pptx)
    pdf_path = os.path.abspath(pdf_path)
    print("[PowerPoint COM] 原厂渲染中……")

    pythoncom.CoInitialize()
    app = None
    pres = None
    try:
        app = win32com.client.Dispatch("PowerPoint.Application")
        # ReadOnly=True, Untitled=False, WithWindow=False
        pres = app.Presentations.Open(pptx, True, False, False)
        pres.SaveAs(pdf_path, 32)
        return True
    except Exception as e:
        print(f"❌ PowerPoint 转换失败: {e}")
        return False
    finally:
        try:
            if pres is not None:
                pres.Close()
        except Exception:
            pass
        try:
            if app is not None:
                app.Quit()
        except Exception:
            pass
        pythoncom.CoUninitialize()


def main():
    pp = project_paths()
    pptx = sys.argv[1] if len(sys.argv) > 1 else pp["pptx"]
    if not pptx or not os.path.exists(pptx):
        print("ERROR: 没找到 .pptx。请把 PPT 放到项目目录，或显式传入路径。")
        sys.exit(1)

    os.makedirs(pp["build"], exist_ok=True)
    pdf = pp["pdf"]
    stem = os.path.splitext(os.path.basename(pptx))[0]
    pdf = os.path.join(pp["build"], stem + ".pdf")

    print(f"源文件 : {pptx}")
    print(f"目标PDF: {pdf}")

    soffice = find_soffice()
    ok = False
    if soffice:
        ok = via_soffice(soffice, pptx, pp["build"])
    else:
        print("未检测到 LibreOffice，改用 PowerPoint COM。")
        ok = via_powerpoint(pptx, pdf)

    if ok and os.path.exists(pdf):
        print(f"✅ 转换完成: {pdf}  ({os.path.getsize(pdf)} bytes)")
    else:
        print("❌ 转换失败：请安装 LibreOffice，或确认 PowerPoint 已正确安装。")
        sys.exit(1)


if __name__ == "__main__":
    main()
