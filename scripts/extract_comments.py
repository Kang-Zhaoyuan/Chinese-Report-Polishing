#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Word 批注与修订提取器 (extract_comments.py)

从 .docx 压缩包中的 word/document.xml 与 word/comments.xml 提取：
1. 所有批注的元信息（ID、作者、时间、批注正文）及其锚定段落上下文（使用 [[...]] 标出批注起止范围）；
2. 所有修订记录（w:ins 插入与 w:del 删除），附带段落位置编号（P{n} / T{m}R{r}C{c}）。

用法:
  python scripts/extract_comments.py <docx_path> [--output <md_path>]
"""

import argparse
import os
import sys
import zipfile
import xml.etree.ElementTree as ET

if sys.platform == 'win32' and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

W_NS = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'


def _attr(elem, name, default=''):
    return elem.attrib.get(W_NS + name, elem.attrib.get(name, default))


def _collect_comment_text(comment_elem):
    parts = []
    for p in comment_elem.findall(f'.//{W_NS}p'):
        p_text = ''.join(t.text or '' for t in p.findall(f'.//{W_NS}t'))
        if p_text:
            parts.append(p_text)
    if parts:
        return '\n'.join(parts).strip()
    return ''.join(comment_elem.itertext()).strip()


def _render_paragraph_with_anchor(p_elem, target_cid, pre_active=False):
    """递归遍历段落节点，将目标批注范围以 [[...]] 标出。"""
    tokens = []
    opened = pre_active
    closed = False
    if pre_active:
        tokens.append('[[')

    def walk(node):
        nonlocal opened, closed
        tag = node.tag
        if tag == W_NS + 'commentRangeStart':
            if _attr(node, 'id') == target_cid and not opened:
                tokens.append('[[')
                opened = True
            return
        if tag == W_NS + 'commentRangeEnd':
            if _attr(node, 'id') == target_cid and opened and not closed:
                tokens.append(']]')
                closed = True
            return
        if tag == W_NS + 'commentReference':
            if _attr(node, 'id') == target_cid and not opened:
                tokens.append('[[]]')
                opened = True
                closed = True
            return
        if tag == W_NS + 't':
            if node.text:
                tokens.append(node.text)
            return
        if tag == W_NS + 'tab':
            tokens.append('\t')
            return
        if tag == W_NS + 'br':
            tokens.append('\n')
            return
        if tag == W_NS + 'delText':
            return
        for child in node:
            walk(child)

    walk(p_elem)
    if opened and not closed:
        tokens.append(']]')
    return ''.join(tokens).strip()


def _plain_para_text(p_elem):
    parts = []
    for node in p_elem.iter():
        if node.tag == W_NS + 't' and node.text:
            parts.append(node.text)
        elif node.tag == W_NS + 'tab':
            parts.append('\t')
    return ''.join(parts).strip()


def _iter_paragraphs_with_loc(body):
    """按文档顺序产出 (loc_id, p_elem, body_level_events_before, body_level_events_after)。"""
    p_counter = 0
    tbl_counter = 0
    for child in body:
        tag = child.tag
        if tag == W_NS + 'p':
            raw = ''.join(child.itertext()).strip()
            if raw:
                p_counter += 1
                yield f'P{p_counter}', child
            else:
                yield None, child
        elif tag == W_NS + 'tbl':
            tbl_counter += 1
            for r_idx, row in enumerate(child.findall(f'./{W_NS}tr'), 1):
                for c_idx, cell in enumerate(row.findall(f'./{W_NS}tc'), 1):
                    for p in cell.findall(f'.//{W_NS}p'):
                        yield f'T{tbl_counter}R{r_idx}C{c_idx}', p


def extract_comments_and_revisions(docx_path):
    """从 .docx 中提取批注、锚定上下文与修订（插入/删除）。"""
    comments_meta = {}
    with zipfile.ZipFile(docx_path, 'r') as z:
        names = set(z.namelist())
        if 'word/comments.xml' in names:
            c_root = ET.fromstring(z.read('word/comments.xml'))
            for c_el in c_root.findall(f'.//{W_NS}comment'):
                cid = _attr(c_el, 'id')
                comments_meta[cid] = {
                    'id': cid,
                    'author': _attr(c_el, 'author'),
                    'date': _attr(c_el, 'date'),
                    'text': _collect_comment_text(c_el),
                }

        doc_root = ET.fromstring(z.read('word/document.xml'))

    body = doc_root.find(f'{W_NS}body')
    if body is None:
        return {'comments': [], 'insertions': [], 'deletions': []}

    comment_anchors = {cid: [] for cid in comments_meta}
    active_cids = set()
    insertions = []
    deletions = []

    p_counter = 0
    tbl_counter = 0

    def process_paragraph(loc_id, p_elem):
        nonlocal active_cids
        pre_active_cids = set(active_cids)
        cids_in_p = set(active_cids)
        for node in p_elem.iter():
            if node.tag == W_NS + 'commentRangeStart':
                cid = _attr(node, 'id')
                cids_in_p.add(cid)
                active_cids.add(cid)
            elif node.tag == W_NS + 'commentRangeEnd':
                cid = _attr(node, 'id')
                cids_in_p.add(cid)
                active_cids.discard(cid)
            elif node.tag == W_NS + 'commentReference':
                cid = _attr(node, 'id')
                cids_in_p.add(cid)

        for cid in sorted(cids_in_p, key=lambda x: (len(x), x)):
            if cid in comment_anchors:
                pre = cid in pre_active_cids
                anchored = _render_paragraph_with_anchor(p_elem, cid, pre_active=pre)
                if anchored:
                    comment_anchors[cid].append((loc_id or 'P?', anchored))

        para_preview = _plain_para_text(p_elem)
        for ins in p_elem.findall(f'.//{W_NS}ins'):
            ins_text = ''.join(t.text or '' for t in ins.findall(f'.//{W_NS}t')).strip()
            if ins_text:
                insertions.append({
                    'location': loc_id or 'P?',
                    'author': _attr(ins, 'author'),
                    'date': _attr(ins, 'date'),
                    'text': ins_text,
                    'context': para_preview,
                })

        for del_el in p_elem.findall(f'.//{W_NS}del'):
            del_text = ''.join(t.text or '' for t in del_el.findall(f'.//{W_NS}delText')).strip()
            if del_text:
                deletions.append({
                    'location': loc_id or 'P?',
                    'author': _attr(del_el, 'author'),
                    'date': _attr(del_el, 'date'),
                    'text': del_text,
                    'context': para_preview,
                })

    for child in body:
        tag = child.tag
        if tag == W_NS + 'commentRangeStart':
            active_cids.add(_attr(child, 'id'))
        elif tag == W_NS + 'commentRangeEnd':
            active_cids.discard(_attr(child, 'id'))
        elif tag == W_NS + 'p':
            raw = ''.join(child.itertext()).strip()
            loc_id = None
            if raw:
                p_counter += 1
                loc_id = f'P{p_counter}'
            process_paragraph(loc_id, child)
        elif tag == W_NS + 'tbl':
            tbl_counter += 1
            for r_idx, row in enumerate(child.findall(f'./{W_NS}tr'), 1):
                for c_idx, cell in enumerate(row.findall(f'./{W_NS}tc'), 1):
                    for p in cell.findall(f'.//{W_NS}p'):
                        process_paragraph(f'T{tbl_counter}R{r_idx}C{c_idx}', p)

    comments = []
    for cid, meta in comments_meta.items():
        comments.append({
            **meta,
            'anchors': comment_anchors.get(cid, []),
        })

    return {
        'comments': comments,
        'insertions': insertions,
        'deletions': deletions,
    }


def format_markdown_report(data, src_name):
    """将提取结果格式化为 Markdown 报告。"""
    lines = [
        f'# 批注与修订提取报告：{src_name}',
        '',
        f"- 批注总数：{len(data['comments'])}",
        f"- 修订插入（`w:ins`）：{len(data['insertions'])}",
        f"- 修订删除（`w:del`）：{len(data['deletions'])}",
        '',
        '## 1. 批注列表',
        '',
    ]

    if not data['comments']:
        lines.append('（无批注）')
        lines.append('')
    else:
        for c in data['comments']:
            author = c['author'] or '未知作者'
            date = c['date'] or '未知时间'
            lines.append(f"### 批注 #{c['id']}（{author} | {date}）")
            lines.append('')
            lines.append(f"- **批注内容**：{c['text']}")
            if c['anchors']:
                for loc_id, anchored_text in c['anchors']:
                    lines.append(f"- **锚定位置 `{loc_id}`**：{anchored_text}")
            else:
                lines.append('- **锚定位置**：未找到正文锚点')
            lines.append('')

    lines.append('## 2. 修订插入（`w:ins`）')
    lines.append('')
    if not data['insertions']:
        lines.append('（无插入记录）')
        lines.append('')
    else:
        for ins in data['insertions']:
            author = ins['author'] or '未知作者'
            lines.append(f"- **`{ins['location']}`**（{author} | {ins['date']}）：插入 `{ins['text']}`")
        lines.append('')

    lines.append('## 3. 修订删除（`w:del`）')
    lines.append('')
    if not data['deletions']:
        lines.append('（无删除记录）')
        lines.append('')
    else:
        for d in data['deletions']:
            author = d['author'] or '未知作者'
            lines.append(f"- **`{d['location']}`**（{author} | {d['date']}）：删除 `{d['text']}`")
        lines.append('')

    return '\n'.join(lines)


def main():
    parser = argparse.ArgumentParser(description='提取 .docx 文件中的批注（含锚定上下文）与修订记录')
    parser.add_argument('docx_path', help='.docx 文件路径')
    parser.add_argument('--output', '-o', help='输出 Markdown 文件路径（可选）')
    args = parser.parse_args()

    data = extract_comments_and_revisions(args.docx_path)
    report = format_markdown_report(data, os.path.basename(args.docx_path))

    if args.output:
        with open(args.output, 'w', encoding='utf-8') as f:
            f.write(report)
        print(f"已写入批注报告: {args.output}")
    else:
        print(report)


if __name__ == '__main__':
    main()
