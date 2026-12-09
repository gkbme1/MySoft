# -*- coding: utf-8 -*-
"""
软著申报材料生成公共函数：源程序鉴别材料（每页50行、页眉含软件名称版本与页码）
与用户操作手册（封面、目录、章节、截图、表格、页眉页码）的 Word 文档排版。
"""

import os
import unicodedata

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK, WD_LINE_SPACING
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, "软著申报材料输出")

LINES_PER_PAGE = 50          # 源程序每页行数（版权中心要求每页不少于50行）
MAX_LINE_WIDTH = 96          # 源程序单行最大显示宽度（中文按2计），超出部分折行续排
FRONT_BACK_PAGES = 30        # 超过60页时提交前30页 + 后30页


# ==================== 通用排版工具 ====================

def set_run_font(run, size=None, bold=None, east="宋体", west="Times New Roman", color=None):
    run.font.name = west
    run._element.rPr.rFonts.set(qn("w:eastAsia"), east)
    if size is not None:
        run.font.size = Pt(size)
    if bold is not None:
        run.font.bold = bold
    if color is not None:
        run.font.color.rgb = RGBColor.from_string(color)


def add_field(paragraph, instr, size=9):
    """插入 Word 域（如 PAGE、TOC），打开文档时自动计算"""
    run = paragraph.add_run()
    set_run_font(run, size)
    fld_begin = OxmlElement("w:fldChar")
    fld_begin.set(qn("w:fldCharType"), "begin")
    instr_el = OxmlElement("w:instrText")
    instr_el.set(qn("xml:space"), "preserve")
    instr_el.text = instr
    fld_sep = OxmlElement("w:fldChar")
    fld_sep.set(qn("w:fldCharType"), "separate")
    txt = OxmlElement("w:t")
    txt.text = "1" if "PAGE" in instr else "（请在 Word 中右键“更新域”生成目录）"
    fld_end = OxmlElement("w:fldChar")
    fld_end.set(qn("w:fldCharType"), "end")
    for el in (fld_begin, instr_el, fld_sep, txt, fld_end):
        run._r.append(el)


def set_update_fields_on_open(doc):
    settings = doc.settings.element
    el = OxmlElement("w:updateFields")
    el.set(qn("w:val"), "true")
    settings.append(el)


def set_header(section, left_text, right_prefix="第 ", right_suffix=" 页"):
    """页眉：左侧软件名称+版本，右侧页码（PAGE 域）"""
    section.header.is_linked_to_previous = False
    hdr = section.header
    p = hdr.paragraphs[0]
    p.text = ""
    p.alignment = WD_ALIGN_PARAGRAPH.LEFT
    tab_stop_pos = section.page_width - section.left_margin - section.right_margin
    p.paragraph_format.tab_stops.add_tab_stop(tab_stop_pos, alignment=2)  # 右对齐制表位
    r = p.add_run(left_text + "\t" + right_prefix)
    set_run_font(r, 9)
    add_field(p, "PAGE", 9)
    r2 = p.add_run(right_suffix)
    set_run_font(r2, 9)
    # 页眉下边框
    p_pr = p._p.get_or_add_pPr()
    bdr = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", "808080")):
        bottom.set(qn(k), v)
    bdr.append(bottom)
    p_pr.append(bdr)


def page_setup(section, top=2.2, bottom=1.8, left=2.2, right=2.0):
    section.page_width = Cm(21.0)
    section.page_height = Cm(29.7)
    section.top_margin = Cm(top)
    section.bottom_margin = Cm(bottom)
    section.left_margin = Cm(left)
    section.right_margin = Cm(right)
    section.header_distance = Cm(1.0)
    section.footer_distance = Cm(0.8)


def display_width(text):
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def wrap_line(line, width=MAX_LINE_WIDTH):
    """将超长代码行按显示宽度折为多行，保证代码完整、不截断"""
    line = line.replace("\t", "    ").rstrip()
    if display_width(line) <= width:
        return [line]
    parts, cur, cur_w = [], "", 0
    for ch in line:
        w = 2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1
        if cur_w + w > width:
            parts.append(cur)
            cur, cur_w = "    ", 4
        cur += ch
        cur_w += w
    if cur.strip():
        parts.append(cur)
    return parts


# ==================== 源程序鉴别材料 ====================

def collect_source_lines(project_dir, files):
    """按给定顺序读取源文件，去除空行，长行折行；返回物理行列表"""
    lines = []
    for rel in files:
        path = os.path.join(project_dir, rel)
        with open(path, encoding="utf-8") as f:
            for raw in f.read().splitlines():
                if not raw.strip():
                    continue
                lines.extend(wrap_line(raw))
    return lines


def build_source_doc(software_full, project_dir, files, out_name):
    lines = collect_source_lines(project_dir, files)
    pages = [lines[i:i + LINES_PER_PAGE] for i in range(0, len(lines), LINES_PER_PAGE)]
    total_pages = len(pages)
    if total_pages > FRONT_BACK_PAGES * 2:
        selected = pages[:FRONT_BACK_PAGES] + pages[-FRONT_BACK_PAGES:]
    else:
        selected = pages

    doc = Document()
    sec = doc.sections[0]
    page_setup(sec, top=1.9, bottom=1.2, left=2.0, right=1.6)
    set_header(sec, software_full)

    style = doc.styles["Normal"]
    style.font.size = Pt(7.5)
    for idx, page in enumerate(selected):
        for j, ln in enumerate(page):
            p = doc.add_paragraph()
            pf = p.paragraph_format
            pf.space_before = Pt(0)
            pf.space_after = Pt(0)
            pf.line_spacing_rule = WD_LINE_SPACING.EXACTLY
            pf.line_spacing = Pt(14.4)
            pf.widow_control = False
            r = p.add_run(ln if ln else " ")
            set_run_font(r, 7.5, east="宋体", west="Courier New")
            if j == len(page) - 1 and idx != len(selected) - 1:
                r.add_break(WD_BREAK.PAGE)
    out_path = os.path.join(OUT_DIR, out_name)
    doc.save(out_path)
    return {"lines": len(lines), "pages_total": total_pages, "pages_submitted": len(selected), "path": out_path}


# ==================== 用户操作手册 ====================

class ManualBuilder:
    """用户操作手册排版器：按内容块列表生成 Word 文档"""

    def __init__(self, software_full, shots_dir, toc_entries=None):
        self.toc_entries = toc_entries
        self.headings = []
        self.software_full = software_full
        self.shots_dir = shots_dir
        self.doc = Document()
        self.fig_no = {}
        self.tab_no = {}
        self.chapter = 0
        sec = self.doc.sections[0]
        page_setup(sec)
        normal = self.doc.styles["Normal"]
        normal.font.size = Pt(10.5)
        normal.font.name = "Times New Roman"
        normal.element.rPr.rFonts.set(qn("w:eastAsia"), "宋体")
        for lvl, size in ((1, 16), (2, 13), (3, 11.5)):
            st = self.doc.styles[f"Heading {lvl}"]
            st.font.size = Pt(size)
            st.font.bold = True
            st.font.color.rgb = RGBColor(0, 0, 0)
            st.font.name = "Times New Roman"
            st.element.rPr.rFonts.set(qn("w:eastAsia"), "黑体")

    # ---------- 封面与目录 ----------
    def cover(self, meta_rows):
        d = self.doc
        for _ in range(5):
            d.add_paragraph()
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(p.add_run(self.software_full), 22, True, east="黑体")
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(18)
        set_run_font(p.add_run("用 户 操 作 手 册"), 26, True, east="黑体")
        for _ in range(6):
            d.add_paragraph()
        t = d.add_table(rows=0, cols=2)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for k, v in meta_rows:
            cells = t.add_row().cells
            cells[0].width = Cm(4)
            cells[1].width = Cm(9)
            set_run_font(cells[0].paragraphs[0].add_run(k), 12, True)
            set_run_font(cells[1].paragraphs[0].add_run(v), 12)
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

        # 封面不显示页眉；目录与正文页眉统一
        sec = d.sections[0]
        sec.different_first_page_header_footer = True
        set_header(sec, f"{self.software_full}    用户操作手册")
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(p.add_run("目    录"), 16, True, east="黑体")
        # 静态目录：页码由第一遍排版后的 PDF 计算得到（toc_entries），第一遍使用占位页码
        entries = self.toc_entries or []
        tab_pos = sec.page_width - sec.left_margin - sec.right_margin
        for level, title, page in entries:
            tp = d.add_paragraph()
            pf = tp.paragraph_format
            pf.left_indent = Pt(0 if level == 1 else 21)
            pf.space_after = Pt(2)
            pf.line_spacing = 1.25
            pf.tab_stops.add_tab_stop(tab_pos, alignment=2, leader=1)  # 右对齐 + 点线前导符
            set_run_font(tp.add_run(f"{title}\t{page}"), 10.5 if level == 1 else 10, level == 1)
        d.add_paragraph().add_run().add_break(WD_BREAK.PAGE)

    # ---------- 内容块 ----------
    def h1(self, text):
        self.chapter += 1
        self.fig_no[self.chapter] = 0
        self.tab_no[self.chapter] = 0
        if self.chapter > 1:
            self.doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)
        title = f"第{self.chapter}章  {text}"
        self.headings.append((1, title))
        self.doc.add_heading(title, level=1)

    def h2(self, text):
        self.headings.append((2, text))
        self.doc.add_heading(text, level=2)

    def h3(self, text):
        self.doc.add_heading(text, level=3)

    def para(self, text, bold_prefix=None):
        p = self.doc.add_paragraph()
        pf = p.paragraph_format
        pf.first_line_indent = Pt(21)
        pf.line_spacing = 1.5
        pf.space_after = Pt(3)
        if bold_prefix:
            set_run_font(p.add_run(bold_prefix), 10.5, True)
        set_run_font(p.add_run(text), 10.5)
        return p

    def bullets(self, items, numbered=False):
        for i, it in enumerate(items, 1):
            p = self.doc.add_paragraph()
            pf = p.paragraph_format
            pf.left_indent = Pt(21)
            pf.first_line_indent = Pt(-14)
            pf.line_spacing = 1.4
            pf.space_after = Pt(2)
            mark = f"{i}. " if numbered else "• "
            if isinstance(it, tuple):
                set_run_font(p.add_run(mark + it[0]), 10.5, True)
                set_run_font(p.add_run(it[1]), 10.5)
            else:
                set_run_font(p.add_run(mark + it), 10.5)

    def steps(self, items):
        self.bullets(items, numbered=True)

    def note(self, text, title="说明："):
        t = self.doc.add_table(rows=1, cols=1)
        t.style = "Table Grid"
        cell = t.rows[0].cells[0]
        shade = OxmlElement("w:shd")
        shade.set(qn("w:val"), "clear")
        shade.set(qn("w:fill"), "F2F5F9")
        cell._tc.get_or_add_tcPr().append(shade)
        p = cell.paragraphs[0]
        p.paragraph_format.line_spacing = 1.4
        set_run_font(p.add_run(title), 10, True)
        set_run_font(p.add_run(text), 10)
        self.doc.add_paragraph()

    def table(self, caption, headers, rows, widths=None):
        self.tab_no[self.chapter] += 1
        cp = self.doc.add_paragraph()
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        set_run_font(cp.add_run(f"表 {self.chapter}-{self.tab_no[self.chapter]}  {caption}"), 9.5, True, east="黑体")
        t = self.doc.add_table(rows=1, cols=len(headers))
        t.style = "Table Grid"
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        for i, h in enumerate(headers):
            c = t.rows[0].cells[i]
            shade = OxmlElement("w:shd")
            shade.set(qn("w:val"), "clear")
            shade.set(qn("w:fill"), "DCE6F1")
            c._tc.get_or_add_tcPr().append(shade)
            set_run_font(c.paragraphs[0].add_run(h), 9.5, True)
        for row in rows:
            cells = t.add_row().cells
            for i, v in enumerate(row):
                set_run_font(cells[i].paragraphs[0].add_run(str(v)), 9.5)
        if widths:
            for row in t.rows:
                for i, w in enumerate(widths):
                    row.cells[i].width = Cm(w)
        self.doc.add_paragraph()

    def image(self, filename, caption, width_cm=16.5):
        path = filename if os.path.isabs(filename) else os.path.join(self.shots_dir, filename)
        if not os.path.exists(path):
            raise FileNotFoundError(path)
        self.fig_no[self.chapter] += 1
        p = self.doc.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(path, width=Cm(width_cm))
        cp = self.doc.add_paragraph()
        cp.alignment = WD_ALIGN_PARAGRAPH.CENTER
        cp.paragraph_format.space_after = Pt(8)
        set_run_font(cp.add_run(f"图 {self.chapter}-{self.fig_no[self.chapter]}  {caption}"), 9.5, True, east="黑体")

    def render(self, blocks):
        """依次渲染内容块：(类型, 参数...)"""
        for b in blocks:
            kind, args = b[0], b[1:]
            getattr(self, kind)(*args)

    def save(self, out_name):
        path = os.path.join(OUT_DIR, out_name)
        self.doc.save(path)
        return path


# ==================== 功能结构图 ====================

def draw_structure_chart(title, modules, out_path):
    """绘制软件功能结构图：顶层为软件名称，第二层为功能模块（竖排），第三层为子功能"""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.patches import FancyBboxPatch

    plt.rcParams["font.sans-serif"] = ["Microsoft YaHei", "SimHei", "Noto Sans CJK SC", "WenQuanYi Zen Hei"]
    plt.rcParams["axes.unicode_minus"] = False
    n = len(modules)
    max_sub = max(len(m[1]) for m in modules)
    rows = 3.2 + max_sub * 0.62
    unit_in = 0.78                       # 每列宽度（英寸）
    fig, ax = plt.subplots(figsize=(n * unit_in, rows * 0.5), dpi=200)
    ax.set_xlim(0, n)
    ax.set_ylim(0, rows)
    ax.axis("off")

    top_y = rows - 0.45
    ax.add_patch(FancyBboxPatch((n / 2 - min(n / 2 - 0.1, 3.0), top_y - 0.28), 2 * min(n / 2 - 0.1, 3.0), 0.56,
                                boxstyle="round,pad=0.02", fc="#1e3a5f", ec="#1e3a5f"))
    ax.text(n / 2, top_y, title, ha="center", va="center", color="white", fontsize=10, fontweight="bold")
    bus_y = top_y - 0.55
    ax.plot([n / 2, n / 2], [top_y - 0.28, bus_y], color="#475569", lw=1.0)
    ax.plot([0.5, n - 0.5], [bus_y, bus_y], color="#475569", lw=1.0)
    mod_top, mod_h = bus_y - 0.15, 1.5
    for i, (name, subs) in enumerate(modules):
        x = i + 0.5
        ax.plot([x, x], [bus_y, mod_top], color="#475569", lw=1.0)
        ax.add_patch(FancyBboxPatch((x - 0.4, mod_top - mod_h), 0.8, mod_h, boxstyle="round,pad=0.02",
                                    fc="#dbeafe", ec="#2563eb", lw=1.0))
        half = (len(name) + 1) // 2 if len(name) > 4 else len(name)
        label = "\n".join(name[k:k + half] for k in range(0, len(name), half))
        ax.text(x, mod_top - mod_h / 2, label, ha="center", va="center", fontsize=7.5,
                fontweight="bold", color="#1e3a8a", linespacing=1.3)
        prev = mod_top - mod_h
        for j, sub in enumerate(subs):
            y = mod_top - mod_h - 0.42 - j * 0.62
            ax.plot([x, x], [prev, y + 0.24], color="#94a3b8", lw=0.8)
            ax.add_patch(FancyBboxPatch((x - 0.44, y - 0.24), 0.88, 0.48, boxstyle="round,pad=0.01",
                                        fc="#f8fafc", ec="#94a3b8", lw=0.8))
            ax.text(x, y, sub, ha="center", va="center", fontsize=6.2, color="#334155")
            prev = y - 0.24
    fig.tight_layout(pad=0.2)
    fig.savefig(out_path, facecolor="white")
    plt.close(fig)
    return out_path
