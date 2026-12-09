#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Word 紧凑排版工程引擎 (Word Layout Engine)
作为 Chinese-Report-Polishing 的可选后处理脚手架，实现：
1. 8523 dxa 表格与代码框收窄居中几何基准（留出 302 dxa 呼吸内缩量）
2. 容器边框 (tblBorders: #D9D9D9 细实线) 与单元格内边距 (tblCellMar: 80/100 dxa) 规范
3. 核心大章节另起新页（Page Break Before）强制硬约束
4. 代码框单行容量极限（68 字符法则，严禁非必要过早折行）
5. VS Code Beautifier 风格行尾注释垂直列对齐与单行长注释顶格分工
6. 1x1 代码框流式跨页（不设置 cantSplit，单元格内不设 keepNext，配合 compatibilityMode="15" 平滑跨页）
7. 空行三态法则（代码框上不空下空、数据表与图表上下皆空）
8. 双轨西文字体 (Consolas / Times New Roman) 与宋体混排
9. Word 原生公式 (OMML m:oMath) 自动分词与注入
10. Word COM / PowerShell 无损格式导出 (.doc / .pdf)
"""

from copy import deepcopy
import os
from pathlib import Path
import re
import tempfile
import textwrap
import zipfile
from lxml import etree
from docx import Document
from docx.shared import Pt, RGBColor
from docx.oxml import OxmlElement, parse_xml
from docx.oxml.ns import qn, nsdecls
from docx.text.paragraph import Paragraph
from docx.enum.text import WD_ALIGN_PARAGRAPH

M_NS = "http://schemas.openxmlformats.org/officeDocument/2006/math"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# 基准定死数值常量 (基于用户批注与 A4 版心精确计算)
PAGE_BODY_WIDTH_DXA = 9127  # A4 纸张在左右边距 1418/1361 dxa 下的正文版心宽度
BOX_BENCHMARK_WIDTH_DXA = 8523  # 表格与代码框收窄基准宽度 (约 150.3 mm / 426.15 pt)
BREATHING_PAD_DXA = 302  # 两侧呼吸留白内边距 (9127 - 8523) / 2
CODE_MAX_CHARS = 68  # Consolas 11pt 在 8523 dxa 下的最大单行安全字符容量
COMMENT_ALIGN_BASE_COL = 44  # VS Code Beautifier 风格行尾注释默认参考列
BORDER_COLOR_HEX = "D9D9D9"  # 边框默认统一浅灰色


def set_run_font(run, ascii_font: str = "Times New Roman", size_pt: float = 11.0, bold: bool = False):
    """设置单个 Run 的中西文字体、字号与粗体属性。"""
    run.font.name = ascii_font
    run.font.size = Pt(size_pt)
    run.bold = bold
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.get_or_add_rFonts()
    rFonts.set(qn("w:ascii"), ascii_font)
    rFonts.set(qn("w:hAnsi"), ascii_font)
    rFonts.set(qn("w:cs"), ascii_font)
    rFonts.set(qn("w:eastAsia"), "宋体")


def create_omath_element(expr: str, size_pt: float = 11.0):
    """
    将数学表达式字符串转换为 Word 原生 OMML (<m:oMath>) 节点。
    单字母变量默认斜体，多字母标识符、运算符与数字直立体 (<m:sty m:val="p"/>)。
    使用 XML 元素 API 设置文本节点，避免直接拼接未经转义的内容。
    """
    half_pts = int(round(size_pt * 2))
    omath = parse_xml(f'<m:oMath {nsdecls("m", "w")}/>')
    tokens = re.findall(r'[A-Za-z_]+|\d+|->|[∈≤≥≠=+\-*/(),\[\]<>≤≥&|]|\s+|.', expr)
    for tok in tokens:
        if not tok:
            continue
        is_single_var = bool(re.fullmatch(r'[A-Za-z]', tok))
        
        r = OxmlElement('m:r')
        rPr = OxmlElement('m:rPr')
        if not is_single_var:
            sty = OxmlElement('m:sty')
            sty.set(qn('m:val'), 'p')
            rPr.append(sty)
        r.append(rPr)
        
        w_rPr = OxmlElement('w:rPr')
        rFonts = OxmlElement('w:rFonts')
        rFonts.set(qn('w:ascii'), 'Cambria Math')
        rFonts.set(qn('w:hAnsi'), 'Cambria Math')
        rFonts.set(qn('w:eastAsia'), '宋体')
        rFonts.set(qn('w:cs'), 'Cambria Math')
        w_rPr.append(rFonts)
        
        sz = OxmlElement('w:sz')
        sz.set(qn('w:val'), str(half_pts))
        w_rPr.append(sz)
        
        szCs = OxmlElement('w:szCs')
        szCs.set(qn('w:val'), str(half_pts))
        w_rPr.append(szCs)
        r.append(w_rPr)
        
        t = OxmlElement('m:t')
        t.set(qn('xml:space'), 'preserve')
        t.text = tok
        r.append(t)
        
        omath.append(r)
    return omath


def append_rich_text(p: Paragraph, markup_text: str, size_pt: float = 11.0, bold: bool = False):
    """
    解析 Markdown 内联标记并应用双轨字体：
    - `code` -> Consolas 等宽字体
    - $math$ -> Word 原生 m:oMath 公式
    - 其余文本 -> Times New Roman + 宋体
    """
    pattern = re.compile(r'(`[^`]+`|\$[^$]+\$)')
    pos = 0
    for m in pattern.finditer(markup_text):
        if m.start() > pos:
            plain = markup_text[pos:m.start()]
            r = p.add_run(plain)
            set_run_font(r, "Times New Roman", size_pt=size_pt, bold=bold)
        token = m.group(0)
        if token.startswith('`') and token.endswith('`'):
            code_str = token[1:-1]
            r = p.add_run(code_str)
            set_run_font(r, "Consolas", size_pt=size_pt, bold=bold)
        elif token.startswith('$') and token.endswith('$'):
            math_str = token[1:-1]
            p._p.append(create_omath_element(math_str, size_pt=size_pt))
        pos = m.end()
    if pos < len(markup_text):
        plain = markup_text[pos:]
        r = p.add_run(plain)
        set_run_font(r, "Times New Roman", size_pt=size_pt, bold=bold)


def apply_table_borders_and_margins(tbl_el, border_color: str = BORDER_COLOR_HEX):
    """确保表格拥有标准的 0.5pt 浅灰边框、紧凑内边距与无色透明背景。"""
    tblPr = tbl_el.find(".//" + qn("w:tblPr"))
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        tbl_el.insert(0, tblPr)
    
    # 移除表格级背景底色填充 (w:shd)，确保透明背景
    for shd in list(tblPr.findall(qn("w:shd"))):
        tblPr.remove(shd)

    # 边框设置
    borders = tblPr.find(qn("w:tblBorders"))
    if borders is None:
        borders = OxmlElement("w:tblBorders")
        tblPr.append(borders)
    for border_name in ["top", "left", "bottom", "right", "insideH", "insideV"]:
        b = borders.find(qn(f"w:{border_name}"))
        if b is None:
            b = OxmlElement(f"w:{border_name}")
            borders.append(b)
        b.set(qn("w:val"), "single")
        b.set(qn("w:sz"), "4")
        b.set(qn("w:space"), "0")
        b.set(qn("w:color"), border_color)

    # 单元格默认内边距: 上下 80 dxa, 左右 100 dxa
    cellMar = tblPr.find(qn("w:tblCellMar"))
    if cellMar is None:
        cellMar = OxmlElement("w:tblCellMar")
        tblPr.append(cellMar)
    for side, val in [("top", "80"), ("bottom", "80"), ("left", "100"), ("right", "100")]:
        m = cellMar.find(qn(f"w:{side}"))
        if m is None:
            m = OxmlElement(f"w:{side}")
            cellMar.append(m)
        m.set(qn("w:w"), val)
        m.set(qn("w:type"), "dxa")

    # 清理所有单元格级背景底色 (w:shd) 与冲突的单元格边框/内边距，避免覆盖表格级规范
    for tc in tbl_el.findall(".//" + qn("w:tc")):
        tcPr = tc.find(qn("w:tcPr"))
        if tcPr is not None:
            for tag_name in ("w:shd", "w:tcBorders", "w:tcMar"):
                for el in list(tcPr.findall(qn(tag_name))):
                    tcPr.remove(el)


def align_code_comments(raw_lines, max_chars: int = CODE_MAX_CHARS, base_col: int = COMMENT_ALIGN_BASE_COL):
    """
    针对代码块执行 VS Code Beautifier 风格的注释垂直对齐与双轨分工：
    1. 独立单行长注释（整行以 // 开头）：顶格或保持原缩进，绝不向右推移；
    2. 行尾跟随注释（代码语句后的 //）：在垂直方向列对齐（根据最长代码自适应确定基准列）；
    3. 绝不简单将空格压缩为 2 格。
    """
    parsed = []
    max_code_len = 0
    max_comment_len = 0
    has_trailing_comment = False

    for line in raw_lines:
        stripped = line.rstrip()
        if not stripped:
            parsed.append(('empty', ''))
            continue
        
        # 独立单行长注释 (整行以 // 开头)
        l_stripped = stripped.lstrip()
        if l_stripped.startswith('//'):
            parsed.append(('full_comment', stripped))
            continue
        
        # 包含行尾注释
        if '//' in stripped:
            parts = stripped.split('//', 1)
            code_part = parts[0].rstrip()
            comment_part = '//' + parts[1]
            parsed.append(('trailing', code_part, comment_part))
            if len(code_part) > max_code_len:
                max_code_len = len(code_part)
            if len(comment_part) > max_comment_len:
                max_comment_len = len(comment_part)
            has_trailing_comment = True
        else:
            parsed.append(('code', stripped))

    # 自适应确定行尾注释对齐列：以最长代码长度 + 4 确定基准列，兼顾不超过 max_chars
    if has_trailing_comment:
        target_col = max(max_code_len + 4, base_col)
        if target_col + max_comment_len > max_chars:
            target_col = max(max_code_len + 2, max_chars - max_comment_len)
    else:
        target_col = base_col

    formatted_lines = []
    for item in parsed:
        kind = item[0]
        if kind == 'empty':
            formatted_lines.append('')
        elif kind == 'full_comment':
            formatted_lines.append(item[1])
        elif kind == 'code':
            formatted_lines.append(item[1])
        elif kind == 'trailing':
            code_p = item[1]
            comm_p = item[2]
            pad_spaces = max(2, target_col - len(code_p))
            formatted_lines.append(f"{code_p}{' ' * pad_spaces}{comm_p}")

    return formatted_lines


def make_code_box(
    doc: Document,
    table_template_elem,
    code_text: str,
    allow_split: bool = True,
    width_dxa: int = BOX_BENCHMARK_WIDTH_DXA,
    comment_color: str = "595959",
):
    """
    构建符合 8523 dxa 基准、带外边框与流式跨页原则的 1x1 代码框：
    - 总宽度定死为 width_dxa (默认 8523 dxa)，水平居中
    - 包含单实线浅灰外边框 (tblBorders) 与标准内边距
    - 绝不设置 cantSplit，允许跨页平滑断开
    - 单元格内所有段落均不设置 keepNext，由外侧引导段负责与框首绑定
    - 独立 // 整行注释自动应用 comment_color
    - 单行容量严格遵循 68 字符法则，严禁非必要过早折行
    - VS Code Beautifier 风格行尾注释垂直列对齐
    """
    tbl_el = deepcopy(table_template_elem)
    
    # 1. 规范表格宽度与对齐 (定死 8523 dxa 居中)
    tblPr = tbl_el.find(".//" + qn("w:tblPr"))
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        tbl_el.insert(0, tblPr)
    
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:w"), str(width_dxa))
    tblW.set(qn("w:type"), "dxa")
    
    jc = tblPr.find(qn("w:jc"))
    if jc is None:
        jc = OxmlElement("w:jc")
        tblPr.append(jc)
    jc.set(qn("w:val"), "center")
    
    # 补全标准边框与边距
    apply_table_borders_and_margins(tbl_el, border_color=BORDER_COLOR_HEX)
    
    # 规范网格列宽
    tblGrid = tbl_el.find(".//" + qn("w:tblGrid"))
    if tblGrid is None:
        tblGrid = OxmlElement("w:tblGrid")
        tbl_el.append(tblGrid)
    cols = tblGrid.findall(qn("w:gridCol"))
    if not cols:
        col = OxmlElement("w:gridCol")
        tblGrid.append(col)
        cols = [col]
    cols[0].set(qn("w:w"), str(width_dxa))

    tc = tbl_el.find(".//" + qn("w:tc"))
    for child in list(tc):
        if child.tag != qn("w:tcPr"):
            tc.remove(child)

    # 规范单元格宽度
    tcPr = tc.find(qn("w:tcPr"))
    if tcPr is None:
        tcPr = OxmlElement("w:tcPr")
        tc.insert(0, tcPr)
    tcW = tcPr.find(qn("w:tcW"))
    if tcW is None:
        tcW = OxmlElement("w:tcW")
        tcPr.append(tcW)
    tcW.set(qn("w:w"), str(width_dxa))
    tcW.set(qn("w:type"), "dxa")

    # 显式移除行级 cantSplit，确保允许跨页
    tr = tbl_el.find(".//" + qn("w:tr"))
    if tr is not None:
        trPr = tr.find(qn("w:trPr"))
        if trPr is not None:
            cantSplit = trPr.find(qn("w:cantSplit"))
            if cantSplit is not None and allow_split:
                trPr.remove(cantSplit)

    raw_lines = [ln.rstrip() for ln in code_text.strip("\n").splitlines()]
    # 执行 VS Code Beautifier 风格注释对齐
    aligned_lines = align_code_comments(raw_lines, max_chars=CODE_MAX_CHARS, base_col=COMMENT_ALIGN_BASE_COL)

    for idx, raw_line in enumerate(aligned_lines):
        p_el = OxmlElement("w:p")
        tc.append(p_el)
        p = Paragraph(p_el, doc._body)
        fmt = p.paragraph_format
        if not raw_line.strip():
            fmt.left_indent = Pt(0)
            fmt.first_line_indent = Pt(0)
            fmt.space_before = Pt(0)
            fmt.space_after = Pt(0)
            fmt.line_spacing = 1
            fmt.keep_together = True
            fmt.keep_with_next = False
            pPr = p_el.find(qn("w:pPr"))
            if pPr is not None:
                for kn in list(pPr.findall(qn("w:keepNext"))):
                    pPr.remove(kn)
            r = p.add_run("")
            set_run_font(r, "Consolas", size_pt=11.0, bold=False)
            continue

        leading_spaces = len(raw_line) - len(raw_line.lstrip(" "))
        indent = 2 * leading_spaces
        fmt.left_indent = Pt((indent + 4) * 6.05)
        fmt.first_line_indent = Pt(-4 * 6.05)
        fmt.right_indent = Pt(0)
        fmt.space_before = Pt(0)
        fmt.space_after = Pt(0)
        fmt.line_spacing = 1
        fmt.keep_together = True
        fmt.keep_with_next = False
        pPr = p_el.find(qn("w:pPr"))
        if pPr is not None:
            for kn in list(pPr.findall(qn("w:keepNext"))):
                pPr.remove(kn)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT

        # 单行容量法则：<= 68 字符绝对不进行折行；只有真实超出 68 字符时才折行
        if len(raw_line) <= CODE_MAX_CHARS:
            display = raw_line
        else:
            chunks = textwrap.wrap(
                raw_line,
                width=CODE_MAX_CHARS,
                subsequent_indent="    ",
                break_long_words=False,
                break_on_hyphens=False,
                replace_whitespace=False,
            )
            if len(chunks) > 1 and chunks[-1].strip() == "{":
                chunks[-2] += " {"
                chunks.pop()
            display = "\n".join([chunks[0]] + [x[4:] for x in chunks[1:]]) if chunks else ""

        r = p.add_run(display)
        set_run_font(r, "Consolas", size_pt=11.0, bold=False)
        if comment_color and raw_line.lstrip().startswith("//"):
            r.font.color.rgb = RGBColor.from_string(comment_color)

    return tbl_el


def format_table_width(table_elem, width_dxa: int = BOX_BENCHMARK_WIDTH_DXA, align: str = "center"):
    """
    将任意多行多列数据表格按 8523 dxa 基准进行宽度收窄、边框补全与居中重调：
    - tblW[@w="8523"][@type="dxa"]
    - jc[@val="center"]
    - 补全单实线浅灰边框 (tblBorders) 与内边距
    - 等比例重算各列 gridCol 与 tcW，确保列宽总和精确等于 8523 dxa
    """
    tblPr = table_elem.find(".//" + qn("w:tblPr"))
    if tblPr is None:
        tblPr = OxmlElement("w:tblPr")
        table_elem.insert(0, tblPr)
    
    tblW = tblPr.find(qn("w:tblW"))
    if tblW is None:
        tblW = OxmlElement("w:tblW")
        tblPr.append(tblW)
    tblW.set(qn("w:w"), str(width_dxa))
    tblW.set(qn("w:type"), "dxa")
    
    jc = tblPr.find(qn("w:jc"))
    if jc is None:
        jc = OxmlElement("w:jc")
        tblPr.append(jc)
    jc.set(qn("w:val"), align)

    # 补全标准边框与边距
    apply_table_borders_and_margins(table_elem, border_color=BORDER_COLOR_HEX)

    tblGrid = table_elem.find(".//" + qn("w:tblGrid"))
    if tblGrid is not None:
        cols = tblGrid.findall(qn("w:gridCol"))
        if cols:
            widths = [int(c.attrib.get(qn("w:w"), 0)) for c in cols]
            total_w = sum(widths) if sum(widths) > 0 else len(cols)
            new_widths = [int(round(w * width_dxa / total_w)) for w in widths]
            # 保证总和精确等于 width_dxa
            diff = width_dxa - sum(new_widths)
            new_widths[-1] += diff
            for c, nw in zip(cols, new_widths):
                c.set(qn("w:w"), str(nw))

            # 同步更新各行的单元格宽度
            for tr in table_elem.findall(".//" + qn("w:tr")):
                tcs = tr.findall(".//" + qn("w:tc"))
                for tc, nw in zip(tcs, new_widths):
                    tcPr = tc.get_or_add_tcPr()
                    tcW = tcPr.find(qn("w:tcW"))
                    if tcW is None:
                        tcW = OxmlElement("w:tcW")
                        tcPr.append(tcW)
                    tcW.set(qn("w:w"), str(nw))
                    tcW.set(qn("w:type"), "dxa")


def set_major_section_page_break(paragraph: Paragraph):
    """为核心一级大章节段落设置强制另起新页 (pageBreakBefore)。"""
    pPr = paragraph._element.get_or_add_pPr()
    pb = pPr.find(qn("w:pageBreakBefore"))
    if pb is None:
        pb = OxmlElement("w:pageBreakBefore")
        pPr.append(pb)


def make_spacer(doc: Document, base_p_elem):
    """创建一个标准 11pt 单倍行距空行段落。"""
    el = deepcopy(base_p_elem)
    for child in list(el):
        if child.tag != qn("w:pPr"):
            el.remove(child)
    p = Paragraph(el, doc._body)
    fmt = p.paragraph_format
    fmt.left_indent = Pt(0)
    fmt.first_line_indent = Pt(0)
    fmt.space_before = Pt(0)
    fmt.space_after = Pt(0)
    fmt.line_spacing = 1.0
    fmt.keep_with_next = False
    r = p.add_run("")
    set_run_font(r, "Times New Roman", size_pt=11.0)
    return el


def export_formats_via_word(docx_path: str, doc_path: str = None, pdf_path: str = None):
    """通过 Word COM 导出无损 .doc 与 .pdf。"""
    import win32com.client as win32
    w = win32.DispatchEx('Word.Application')
    w.Visible = False
    w.DisplayAlerts = 0
    d = None
    try:
        d = w.Documents.Open(os.path.abspath(docx_path), ReadOnly=True)
        if doc_path:
            d.SaveAs2(os.path.abspath(doc_path), 0)
        if pdf_path:
            d.ExportAsFixedFormat(os.path.abspath(pdf_path), 17)
    finally:
        if d is not None:
            d.Close(False)
        w.Quit()


_LEGACY_COMPAT_TAGS = {
    "doNotBreakWrappedTables",
    "useWord2002TableStyleRules",
    "doNotBreakConstrainedForcedTable",
    "uiCompat97To2003",
}
_WORD_2013_COMPAT_URI = "http://schemas.microsoft.com/office/word"


def _rewrite_docx_zip(docx_path: str, transform_fn):
    """安全原地重写 .docx 压缩包内容。"""
    docx_path = str(docx_path)
    parent_dir = os.path.dirname(os.path.abspath(docx_path))
    fd, tmp_path = tempfile.mkstemp(suffix=".docx", dir=parent_dir)
    os.close(fd)
    try:
        with zipfile.ZipFile(docx_path, "r") as zin, zipfile.ZipFile(tmp_path, "w", zipfile.ZIP_DEFLATED) as zout:
            for item in zin.infolist():
                data = zin.read(item.filename)
                res = transform_fn(item.filename, data)
                if res is None:
                    continue
                zout.writestr(item, res)
        os.replace(tmp_path, docx_path)
    except Exception:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)
        raise


def upgrade_compatibility_settings(docx_path: str):
    """将 word/settings.xml 中的兼容模式设为 15，并清理阻碍跨页表格折行的遗留兼容标志。"""
    w_compat = f"{{{W_NS}}}compat"
    w_compat_setting = f"{{{W_NS}}}compatSetting"
    w_name = f"{{{W_NS}}}name"
    w_uri = f"{{{W_NS}}}uri"
    w_val = f"{{{W_NS}}}val"

    def transform(filename, data):
        if filename != "word/settings.xml":
            return data
        root = etree.fromstring(data)
        compat = root.find(w_compat)
        if compat is None:
            compat = etree.SubElement(root, w_compat)

        for child in list(root):
            local = etree.QName(child).localname
            if local in _LEGACY_COMPAT_TAGS:
                root.remove(child)

        for child in list(compat):
            local = etree.QName(child).localname
            if local in _LEGACY_COMPAT_TAGS:
                compat.remove(child)

        mode_el = None
        for cs in compat.findall(w_compat_setting):
            if cs.get(w_name) == "compatibilityMode":
                mode_el = cs
                break
        if mode_el is None:
            mode_el = etree.SubElement(compat, w_compat_setting)
            mode_el.set(w_name, "compatibilityMode")
            mode_el.set(w_uri, _WORD_2013_COMPAT_URI)
        mode_el.set(w_val, "15")
        return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)

    _rewrite_docx_zip(docx_path, transform)


def strip_comments_from_xml(root):
    """从 Word XML 根节点移除批注范围标记、批注引用及残留空运行节点。"""
    parent_map = {child: parent for parent in root.iter() for child in parent}
    marker_tags = {
        f"{{{W_NS}}}commentRangeStart",
        f"{{{W_NS}}}commentRangeEnd",
    }
    ref_tag = f"{{{W_NS}}}commentReference"
    r_tag = f"{{{W_NS}}}r"
    rpr_tag = f"{{{W_NS}}}rPr"

    affected_runs = set()
    for el in list(root.iter()):
        if el.tag in marker_tags:
            parent = parent_map.get(el)
            if parent is not None:
                parent.remove(el)
        elif el.tag == ref_tag:
            parent = parent_map.get(el)
            if parent is not None:
                parent.remove(el)
                if parent.tag == r_tag:
                    affected_runs.add(parent)

    for run_el in affected_runs:
        remaining = [c for c in list(run_el) if c.tag != rpr_tag]
        if not remaining:
            parent = parent_map.get(run_el)
            if parent is not None and run_el in list(parent):
                parent.remove(run_el)


def strip_comments_from_docx(docx_path: str):
    """清理 .docx 中的全部批注标记、批注 XML 部件及关联声明。"""
    def transform(filename, data):
        lower = filename.lower()
        if lower.startswith("word/comments") and lower.endswith(".xml"):
            return None
        if filename == "word/document.xml":
            root = etree.fromstring(data)
            strip_comments_from_xml(root)
            return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        if filename == "[Content_Types].xml":
            root = etree.fromstring(data)
            for child in list(root):
                part = child.get("PartName", "")
                if part.lower().startswith("/word/comments"):
                    root.remove(child)
            return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        if filename == "word/_rels/document.xml.rels":
            root = etree.fromstring(data)
            for child in list(root):
                target = child.get("Target", "")
                rel_type = child.get("Type", "")
                if "comments" in target.lower() or "comments" in rel_type.lower():
                    root.remove(child)
            return etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
        return data

    _rewrite_docx_zip(docx_path, transform)


def _make_omath_run(text: str, size_pt: float = 11.0, force_plain: bool = False):
    half_pts = int(round(size_pt * 2))
    is_single_var = (not force_plain) and bool(re.fullmatch(r"[A-Za-z]", text))

    r = OxmlElement("m:r")
    m_rPr = OxmlElement("m:rPr")
    if not is_single_var:
        sty = OxmlElement("m:sty")
        sty.set(qn("m:val"), "p")
        m_rPr.append(sty)
    r.append(m_rPr)

    w_rPr = OxmlElement("w:rPr")
    rFonts = OxmlElement("w:rFonts")
    rFonts.set(qn("w:ascii"), "Cambria Math")
    rFonts.set(qn("w:hAnsi"), "Cambria Math")
    rFonts.set(qn("w:eastAsia"), "宋体")
    rFonts.set(qn("w:cs"), "Cambria Math")
    w_rPr.append(rFonts)

    for tag_name in ("w:sz", "w:szCs"):
        sz = OxmlElement(tag_name)
        sz.set(qn("w:val"), str(half_pts))
        w_rPr.append(sz)
    r.append(w_rPr)

    t = OxmlElement("m:t")
    t.set(qn("xml:space"), "preserve")
    t.text = text
    r.append(t)
    return r


def _read_braced_group(expr: str, pos: int):
    while pos < len(expr) and expr[pos].isspace():
        pos += 1
    if pos >= len(expr) or expr[pos] != "{":
        return "", pos
    depth = 0
    start = pos + 1
    i = pos
    while i < len(expr):
        if expr[i] == "{":
            depth += 1
        elif expr[i] == "}":
            depth -= 1
            if depth == 0:
                return expr[start:i], i + 1
        i += 1
    return expr[start:], len(expr)


def _build_omath_nodes(expr: str, size_pt: float = 11.0):
    nodes = []
    pos = 0
    n = len(expr)
    while pos < n:
        if expr.startswith(r"\frac", pos):
            pos += 5
            num_str, pos = _read_braced_group(expr, pos)
            den_str, pos = _read_braced_group(expr, pos)
            f_el = OxmlElement("m:f")
            num_el = OxmlElement("m:num")
            for child in _build_omath_nodes(num_str, size_pt=size_pt):
                num_el.append(child)
            den_el = OxmlElement("m:den")
            for child in _build_omath_nodes(den_str, size_pt=size_pt):
                den_el.append(child)
            f_el.append(num_el)
            f_el.append(den_el)
            nodes.append(f_el)
        elif expr.startswith(r"\text", pos):
            pos += 5
            txt_str, pos = _read_braced_group(expr, pos)
            if txt_str:
                nodes.append(_make_omath_run(txt_str, size_pt=size_pt, force_plain=True))
        elif expr.startswith(r"\times", pos):
            pos += 6
            nodes.append(_make_omath_run("×", size_pt=size_pt, force_plain=True))
        elif expr.startswith(r"\approx", pos):
            pos += 7
            nodes.append(_make_omath_run("≈", size_pt=size_pt, force_plain=True))
        elif expr.startswith(r"\Delta", pos):
            pos += 6
            nodes.append(_make_omath_run("Δ", size_pt=size_pt, force_plain=True))
        elif expr.startswith(r"\le", pos):
            pos += 3
            nodes.append(_make_omath_run("≤", size_pt=size_pt, force_plain=True))
        elif expr.startswith(r"\ge", pos):
            pos += 3
            nodes.append(_make_omath_run("≥", size_pt=size_pt, force_plain=True))
        elif expr.startswith(r"\neq", pos):
            pos += 4
            nodes.append(_make_omath_run("≠", size_pt=size_pt, force_plain=True))
        elif expr.startswith(r"\%", pos):
            pos += 2
            nodes.append(_make_omath_run("%", size_pt=size_pt, force_plain=True))
        else:
            next_cmd = expr.find("\\", pos)
            chunk = expr[pos:] if next_cmd == -1 else expr[pos:next_cmd]
            if not chunk and next_cmd == pos:
                chunk = expr[pos]
                pos += 1
            else:
                pos = n if next_cmd == -1 else next_cmd
            tokens = re.findall(r"[A-Za-z_]+|\d+|->|[∈≤≥≠=+\-*/(),\[\]<>&|]|\s+|.", chunk)
            for tok in tokens:
                if tok:
                    nodes.append(_make_omath_run(tok, size_pt=size_pt))
    return nodes


def build_display_omath_para(expr: str, size_pt: float = 11.0):
    """构建居中展示型公式段落 (<m:oMathPara><m:oMath>)，支持分式、乘号、约等号、百分号与文本块。"""
    p_el = parse_xml(f'<w:p {nsdecls("w", "m")}/>')
    pPr = OxmlElement("w:pPr")
    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "center")
    pPr.append(jc)
    p_el.append(pPr)

    omath_para = OxmlElement("m:oMathPara")
    omath = OxmlElement("m:oMath")
    for node in _build_omath_nodes(expr, size_pt=size_pt):
        omath.append(node)
    omath_para.append(omath)
    p_el.append(omath_para)
    return p_el


_UNIT_BIND_RE = re.compile(
    r"(?<![A-Za-z0-9_])(\d+(?:\.\d+)?)[ \t\u00A0]+(KiB|MiB|kHz|MHz|GHz|ticks|KB|MB|GB|ms|us|ns|Hz|B|s)(?![A-Za-z0-9_])"
)


def bind_numeric_units(text: str) -> str:
    """使用不换行空格 (U+00A0) 绑定数值与紧随其后的计量单位，防止行末孤立折行。"""
    return _UNIT_BIND_RE.sub("\\1\u00A0\\2", text)


def build_data_table(doc: Document, sectPr, rows, width_dxa: int = BOX_BENCHMARK_WIDTH_DXA, size_pt: float = 9.5):
    """构建 8523 dxa 居中透明数据表，支持 <br> 单元格换行、表头重复、行内防拆与小表紧邻粘连。"""
    tbl_el = OxmlElement("w:tbl")
    tblPr = OxmlElement("w:tblPr")
    tbl_el.append(tblPr)

    tblW = OxmlElement("w:tblW")
    tblW.set(qn("w:w"), str(width_dxa))
    tblW.set(qn("w:type"), "dxa")
    tblPr.append(tblW)

    jc = OxmlElement("w:jc")
    jc.set(qn("w:val"), "center")
    tblPr.append(jc)

    apply_table_borders_and_margins(tbl_el, border_color=BORDER_COLOR_HEX)

    n_rows = len(rows)
    n_cols = len(rows[0]) if rows else 0
    col_widths = []
    if n_cols > 0:
        base_w = width_dxa // n_cols
        col_widths = [base_w] * n_cols
        col_widths[-1] += width_dxa - sum(col_widths)

    tblGrid = OxmlElement("w:tblGrid")
    for cw in col_widths:
        gridCol = OxmlElement("w:gridCol")
        gridCol.set(qn("w:w"), str(cw))
        tblGrid.append(gridCol)
    tbl_el.append(tblGrid)

    for r_idx, row_data in enumerate(rows):
        tr = OxmlElement("w:tr")
        trPr = OxmlElement("w:trPr")
        trPr.append(OxmlElement("w:cantSplit"))
        if r_idx == 0:
            trPr.append(OxmlElement("w:tblHeader"))
        tr.append(trPr)

        for c_idx, cell_val in enumerate(row_data):
            tc = OxmlElement("w:tc")
            tcPr = OxmlElement("w:tcPr")
            tcW = OxmlElement("w:tcW")
            cw = col_widths[c_idx] if c_idx < len(col_widths) else width_dxa
            tcW.set(qn("w:w"), str(cw))
            tcW.set(qn("w:type"), "dxa")
            tcPr.append(tcW)
            tc.append(tcPr)

            lines = re.split(r"<br\s*/?>|\n", str(cell_val))
            for line_text in lines:
                p_el = OxmlElement("w:p")
                tc.append(p_el)
                p = Paragraph(p_el, doc._body)
                fmt = p.paragraph_format
                fmt.space_before = Pt(0)
                fmt.space_after = Pt(0)
                fmt.line_spacing = 1.15
                if n_rows <= 4 and r_idx < n_rows - 1:
                    fmt.keep_with_next = True
                append_rich_text(p, line_text, size_pt=size_pt, bold=(r_idx == 0))
            tr.append(tc)
        tbl_el.append(tr)

    return tbl_el
