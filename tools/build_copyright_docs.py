# -*- coding: utf-8 -*-
"""
一键生成三套软件的软著申报材料：
  1. 源程序鉴别材料：按文件顺序读取全部自研源代码（不含第三方库与数据库文件），
     去除空行、长行折行续排，每页 50 行；超过 60 页时取前 30 页与后 30 页。
  2. 用户操作手册：封面、目录、章节正文、功能结构图、运行截图与表格。
用法：python tools/build_copyright_docs.py
（截图位于 软著申报材料输出/截图/，界面变化后请先重新截图再运行本脚本）
"""

import os
import re
import shutil
import subprocess
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from docgen_common import OUT_DIR, ROOT, ManualBuilder, build_source_doc, draw_structure_chart  # noqa: E402
import manual_energy  # noqa: E402
import manual_mom  # noqa: E402
import manual_qms  # noqa: E402

SYSTEMS = [
    {
        "manual": manual_energy,
        "project": "EnergyMonitorSystem",
        "files": [
            "main.py", "models.py", "energy_engine.py", "energy_planning.py",
            "static/app.js", "static/planning.js", "static/index.html", "static/style.css",
        ],
    },
    {
        "manual": manual_qms,
        "project": "QualityTraceSPCPlatform",
        "files": [
            "qms_main_app.py", "qms_models.py", "spc_analytics.py",
            "qms_quality_service.py", "qms_extension_tabs.py",
        ],
    },
    {
        "manual": manual_mom,
        "project": "WorkshopMOMSystem",
        "files": [
            "server.js", "mom_db.js", "mom_engine.js", "mom_equipment.js", "public/index.html",
        ],
    },
]


def main():
    shots_root = os.path.join(OUT_DIR, "截图")
    for sysdef in SYSTEMS:
        m = sysdef["manual"]
        src = build_source_doc(m.FULL, os.path.join(ROOT, sysdef["project"]), sysdef["files"],
                               f"{m.FULL}_源程序鉴别材料.docx")
        print(f"[源程序] {m.FULL}: 有效代码 {src['lines']} 行, 共 {src['pages_total']} 页, 提交 {src['pages_submitted']} 页")

        shots_dir = os.path.join(shots_root, m.SHOTS)
        chart = draw_structure_chart(m.FULL, m.STRUCTURE, os.path.join(shots_dir, "00_structure.png"))
        out_name = f"{m.FULL}_用户操作手册.docx"
        # 第一遍：生成占位目录，排版后计算各章节所在页码
        first = build_manual(m, shots_dir, chart, None)
        headings = first.headings
        toc = compute_toc(first.save(out_name), headings)
        # 第二遍：写入带真实页码的静态目录
        path = build_manual(m, shots_dir, chart, toc).save(out_name)
        print(f"[手册]   {path}（目录页码{'已计算' if toc and toc[0][2] != '-' else '未计算：未找到 LibreOffice'}）")


def build_manual(m, shots_dir, chart, toc):
    mb = ManualBuilder(m.FULL, shots_dir, toc or [(lv, t, "-") for lv, t in _headings_of(m, shots_dir, chart)])
    mb.cover(m.META)
    mb.render(m.blocks(chart))
    return mb


def _headings_of(m, shots_dir, chart):
    mb = ManualBuilder(m.FULL, shots_dir, [])
    mb.render(m.blocks(chart))
    return mb.headings


def compute_toc(docx_path, headings):
    """用 LibreOffice 将手册转为 PDF，逐页查找标题文字，得到各标题所在页码"""
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice or not shutil.which("pdftotext"):
        return None
    tmp = tempfile.mkdtemp()
    subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", tmp, docx_path],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)
    pdf = os.path.join(tmp, os.path.splitext(os.path.basename(docx_path))[0] + ".pdf")
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True).stdout
    pages = [re.sub(r"\s+", "", pg) for pg in text.split("\f")]
    result, start = [], 2  # 从第 3 页（正文）开始查找，跳过封面与目录
    for level, title in headings:
        key = re.sub(r"\s+", "", title)
        found = next((i for i in range(start, len(pages)) if key in pages[i]), None)
        if found is None:
            result.append((level, title, "-"))
            continue
        start = found
        result.append((level, title, str(found + 1)))
    shutil.rmtree(tmp, ignore_errors=True)
    return result


if __name__ == "__main__":
    main()
