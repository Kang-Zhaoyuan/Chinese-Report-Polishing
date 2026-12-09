"""验证长度计算、逗号绕过、段末扫描和图文材料，不调用模型。"""
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
from prose_metrics import reading_length, split_sentences, split_clauses, comma_only_changes
from scan_syntax import scan_syntax
from scan_redundancy import scan_redundancy, CODE_PRESENTATION_CATEGORY
from scan_visuals import scan_visuals
from doc_parser import load_document_items
from extract_comments import extract_comments_and_revisions
from check_layout import check_word_layout
from word_layout_engine import (
    make_code_box,
    upgrade_compatibility_settings,
    strip_comments_from_xml,
    strip_comments_from_docx,
    build_display_omath_para,
    bind_numeric_units,
    build_data_table,
)
from docx import Document
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt
from xml.etree import ElementTree as ET


def write_document(path, body):
    namespace = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
    with zipfile.ZipFile(path, 'w') as archive:
        archive.writestr('word/document.xml',
                         f'<w:document xmlns:w="{namespace}"><w:body>{body}</w:body></w:document>')


class WordingReviewTests(unittest.TestCase):
    def test_skip_cover_at_saved_page_boundaries(self):
        cover = '<w:p><w:r><w:t>封面字段</w:t></w:r></w:p>'
        boundaries = [
            '<w:p><w:pPr><w:pageBreakBefore/></w:pPr><w:r><w:t>正文内容</w:t></w:r></w:p>',
            '<w:p><w:r><w:t>封面尾行</w:t><w:br w:type="page"/><w:t>正文内容</w:t></w:r></w:p>',
            '<w:p><w:r><w:t>封面尾行</w:t><w:lastRenderedPageBreak/><w:t>正文内容</w:t></w:r></w:p>',
            '<w:p><w:pPr><w:sectPr><w:type w:val="nextPage"/></w:sectPr></w:pPr></w:p>'
            '<w:p><w:r><w:t>正文内容</w:t></w:r></w:p>',
        ]
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'pages.docx'
            for boundary in boundaries:
                with self.subTest(boundary=boundary):
                    write_document(path, cover + boundary)
                    rows = load_document_items(path, skip_first_page=True)
                    self.assertEqual([text for _, text, _ in rows], ['正文内容'])
                    self.assertEqual(rows[0][0], 'P2')

    def test_cli_cover_default_and_override(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'pages.docx'
            cover = '<w:p><w:r><w:t>封面字段</w:t></w:r></w:p>'
            body = '<w:p><w:pPr><w:pageBreakBefore/></w:pPr><w:r><w:t>正文内容</w:t></w:r></w:p>'
            write_document(path, cover + body)
            args = [sys.executable, str(ROOT / 'scripts/check_prose.py'), str(path), '--stage', 'redundancy']
            result = subprocess.run(args, capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertNotIn('封面字段', result.stdout)
            self.assertIn('正文内容', result.stdout)
            result = subprocess.run(args + ['--include-cover'], capture_output=True, encoding='utf-8')
            self.assertIn('封面字段', result.stdout)
            write_document(path, cover)
            result = subprocess.run(args, capture_output=True, encoding='utf-8')
            self.assertEqual(result.returncode, 2)
            self.assertIn('PAGE_BOUNDARY_MISSING', result.stderr)

    def test_missing_visual_returns_pending_status(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'draft.md'
            path.write_text('正文。\n\n<!-- FIGURE: diagram -->', encoding='utf-8')
            for stage in ['visuals', 'all']:
                result = subprocess.run(
                    [sys.executable, str(ROOT / 'scripts/check_prose.py'), str(path), '--stage', stage],
                    capture_output=True, encoding='utf-8')
                self.assertEqual(result.returncode, 3, result.stderr)
                self.assertIn('MATERIALS_PENDING', result.stdout)

    def test_units_and_code(self):
        self.assertEqual(reading_length('“中文”，CPU 512。'), 4)
        self.assertEqual(reading_length('中文 `record->value` assets/ input/data.csv load()。'), 2)
        self.assertEqual(reading_length('数值3.14'), 3)

    def test_token_punctuation_is_not_a_boundary(self):
        self.assertEqual(len(split_clauses('调用 read(fd, buf, 1)，返回结果。')), 2)
        self.assertEqual(len(split_sentences('读取 data.csv。随后调用 load()。')), 2)
        self.assertEqual(split_clauses('首先处理；随后返回。'), ['首先处理', '随后返回'])

    def test_fifteen_boundary(self):
        result = scan_syntax([('P1', '甲' * 15 + '，' + '乙' * 16 + '。', 'p')])
        self.assertEqual(result['max_clause_len'], 15)
        self.assertEqual(result['long_clauses'], [('P1', 16, '乙' * 16)])

    def test_comma_only_bypass_and_real_rewrite(self):
        before = [('P1', '甲' * 19 + '。')]
        after = [('P2', '甲' * 9 + '，' + '甲' * 10 + '。')]
        self.assertEqual(len(comma_only_changes(before, after)), 1)
        self.assertEqual(comma_only_changes(before, [('P2', '甲' * 9 + '。' + '甲' * 10 + '。')]), [])
        self.assertEqual(comma_only_changes(before, [('P2', '乙' * 10 + '。')]), [])

    def test_defensive_hits_and_tail_are_separate(self):
        text = '严格来说先处理输入。而非省略检查，仅用于说明边界。'
        result = scan_redundancy([('P1', text, 'p')])
        hits = [r[2] for r in result['pattern_hits']]
        self.assertTrue({'严格来说', '而非', '仅用于说明'} <= set(hits))
        self.assertNotIn('严格来说', result['paragraph_tails'][0][2])
        self.assertIn('而非', result['paragraph_tails'][0][2])
        self.assertEqual(result['paragraph_tails'][0][3], text)

    def test_code_presentation_candidates_and_context(self):
        examples = [
            '分配语句摘录如下：', '关键部分节选如下：', '代码摘抄如下：',
            '下面展示代码片段。', '以下给出核心实现。', '下面列出相关代码。',
            '以下呈现部分实现。', '核心代码如下：', '相关实现如下所示：',
        ]
        for text in examples:
            with self.subTest(text=text):
                result = scan_redundancy([('P7', text, 'p')])
                hits = [h for h in result['pattern_hits'] if h[1] == CODE_PRESENTATION_CATEGORY]
                self.assertTrue(hits)
                self.assertTrue(all(h[0] == 'P7' and h[3] == text for h in hits))

    def test_code_presentation_does_not_match_plain_description_or_inline_code(self):
        examples = [
            '参数含义如下：', '修改位置如下：', '如下条件成立时返回。',
            '在 allocproc() 创建用户页表后，建立内核页表。',
            '读取 `"代码如下"` 字符串，再返回。',
            '读取 ``"摘录如下"`` 字符串。',
        ]
        for text in examples:
            with self.subTest(text=text):
                result = scan_redundancy([('P1', text, 'p')])
                self.assertFalse(any(h[1] == CODE_PRESENTATION_CATEGORY
                                     for h in result['pattern_hits']))

    def test_code_presentation_cli_is_read_only_and_skips_code_blocks(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            md = temp / 'presentation.md'
            md.write_text('代码摘录如下：\n\n```c\nprintf("代码如下");\n```\n',
                          encoding='utf-8')
            docx = temp / 'presentation.docx'
            cover = '<w:p><w:r><w:t>代码摘录如下：封面</w:t></w:r></w:p>'
            prose = '<w:p><w:pPr><w:pageBreakBefore/></w:pPr><w:r><w:t>代码摘录如下：</w:t></w:r></w:p>'
            code = ('<w:tbl><w:tr><w:tc><w:p><w:r><w:rPr>'
                    '<w:rFonts w:ascii="Consolas"/></w:rPr>'
                    '<w:t>printf("代码如下");</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')
            write_document(docx, cover + prose + code)
            for path in [md, docx]:
                with self.subTest(format=path.suffix):
                    before = path.read_bytes()
                    result = subprocess.run(
                        [sys.executable, str(ROOT / 'scripts/check_prose.py'),
                         str(path), '--stage', 'redundancy'],
                        capture_output=True, encoding='utf-8')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.count(CODE_PRESENTATION_CATEGORY), 1)
                    self.assertNotIn('命中: “代码如下”', result.stdout)
                    self.assertNotIn('封面', result.stdout)
                    self.assertEqual(path.read_bytes(), before)

    def test_visual_assets_and_missing_placeholder(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            path = temp / 'sample.docx'
            w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
            r = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
            xml = f'''<w:document xmlns:w="{w}" xmlns:r="{r}" xmlns:a="urn:a"><w:body>
            <w:p><w:r><w:t>前文说明</w:t></w:r></w:p>
            <w:p><w:r><a:blip r:embed="rId1"/></w:r></w:p>
            <w:tbl><w:tr><w:tc><w:p><w:r><w:t>参数</w:t></w:r></w:p></w:tc>
            <w:tc><w:p><w:r><w:t>值</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
            <w:p><w:r><w:t>后文分析</w:t></w:r></w:p></w:body></w:document>'''
            with zipfile.ZipFile(path, 'w') as archive:
                archive.writestr('word/document.xml', xml)
                archive.writestr('word/_rels/document.xml.rels', '<Relationships><Relationship Id="rId1" Target="media/a.png"/></Relationships>')
                archive.writestr('word/media/a.png', b'example-image-bytes')
            result = scan_visuals(path, temp / 'assets')
            self.assertEqual(result['pending'], [])
            self.assertEqual([g['kind'] for g in result['groups']], ['image', 'table'])
            image = result['groups'][0]
            self.assertEqual(Path(image['images'][0]).read_bytes(), b'example-image-bytes')
            self.assertEqual(image['before'][0]['text'], '前文说明')
            self.assertEqual(image['after'][0]['text'], '后文分析')
            md = temp / 'pending.md'
            md.write_text('正文\n\n<!-- FIGURE: diagram -->', encoding='utf-8')
            self.assertTrue(scan_visuals(md)['pending'])

    def test_cli_exit_status(self):
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            before, after = temp / 'before.md', temp / 'after.md'
            before.write_text('甲' * 19 + '。', encoding='utf-8')
            after.write_text('甲' * 9 + '，' + '甲' * 10 + '。', encoding='utf-8')
            args = [sys.executable, str(ROOT / 'scripts/check_prose.py'), str(after),
                    '--stage', 'syntax', '--check', '--compare-to', str(before)]
            result = subprocess.run(args, capture_output=True)
            self.assertEqual(result.returncode, 1, result.stderr)
            after.write_text('乙' * 10 + '。', encoding='utf-8')
            result = subprocess.run(args, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_exception_matches_one_exact_clause(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / 'sample.md'
            first, second = '甲' * 16, '乙' * 16
            path.write_text(first + '，' + second + '。', encoding='utf-8')
            args = [sys.executable, str(ROOT / 'scripts/check_prose.py'), str(path),
                    '--stage', 'syntax', '--check', '--length-exempt', 'L1:' + first]
            self.assertEqual(subprocess.run(args, capture_output=True).returncode, 1)
            path.write_text(first + '。', encoding='utf-8')
            result = subprocess.run(args, capture_output=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn(first, result.stdout.decode('utf-8'))

    def test_backtick_reading_length_consistency(self):
        self.assertEqual(
            reading_length('读取 `2048` B `worker` 数据'),
            reading_length('读取 2048 B worker 数据'),
        )
        self.assertEqual(reading_length('读取 `2048` B `worker` 数据'), 7)
        self.assertEqual(reading_length('调用 `my_func()` 读取 `buf->data`。'), 4)

    def test_syntax_new_words_and_patterns(self):
        samples = [
            ('P1', '该接口遵守契约并原地缩容句柄。', 'p'),
            ('P2', '该模块承担核心调度任务，负责数据转发工作。', 'p'),
            ('P3', '在遍历链表时，由内核释放节点。', 'p'),
            ('P4', '函数随后递减被覆盖者的 nlink。', 'p'),
            ('P5', '在此之后，系统重新调度。', 'p'),
        ]
        res = scan_syntax(samples)
        cats = [cat for _, cat, _, _ in res['word_and_syntax_hits']]
        self.assertIn('第 11 类：AI 过拟合词汇', cats)
        self.assertTrue(any('人类职责动词' in c for c in cats))
        self.assertTrue(any('介词短语悬垂' in c for c in cats))
        self.assertTrue(any('不及物动词误带宾语' in c for c in cats))
        self.assertTrue(any('指代模糊' in c for c in cats))

    def test_syntax_adjacent_subject_repeats_and_templated_openers(self):
        items = [
            ('P1', '1.1 功能实现', 'p'),
            ('P2', '随后，函数计算偏移量，若条件不满足，函数打开日志。', 'p'),
            ('P3', '函数先校验输入。任一条件不满足时，函数直接返回。', 'p'),
            ('P4', '此外，该函数调用 `foo()` 后，函数名保持不变。', 'p'),
            ('P5', '针对这一问题，方案一采用缓存机制。', 'p'),
            ('P6', '针对这一问题，方案二采用预取策略。', 'p'),
            ('P7', '针对这一问题，方案三采用批量写回。', 'p'),
        ]
        res = scan_syntax(items)
        adj_locs = [loc for loc, _, _ in res['adjacent_subject_repeats']]
        self.assertEqual(adj_locs, ['P2', 'P3'])
        self.assertEqual(len(res['templated_openers']), 1)
        self.assertEqual(res['templated_openers'][0][0], 'P5')
        self.assertEqual(res['templated_openers'][0][1], 'P7')

    def test_redundancy_meta_writing_patterns(self):
        items = [
            ('P1', '本报告对应内核实验，本节主要介绍页表机制，已完成全部手动验证。', 'p'),
        ]
        res = scan_redundancy(items)
        hits = [h[2] for h in res['pattern_hits']]
        self.assertTrue(any('本报告对应' in h for h in hits))
        self.assertTrue(any('本节主要介绍' in h for h in hits))
        self.assertTrue(any('已完成全部手动验证' in h for h in hits))

    def test_extract_comments_and_revisions(self):
        w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
        doc_xml = (
            f'<w:document xmlns:w="{w}"><w:body>'
            f'<w:p><w:r><w:t>前文</w:t></w:r>'
            f'<w:commentRangeStart w:id="0"/>'
            f'<w:r><w:t>原地</w:t></w:r>'
            f'<w:commentRangeEnd w:id="0"/>'
            f'<w:r><w:commentReference w:id="0"/></w:r>'
            f'<w:r><w:t>修改。</w:t></w:r>'
            f'<w:ins w:id="1" w:author="审阅者" w:date="2026-12-09T10:00:00Z">'
            f'<w:r><w:t>补充说明</w:t></w:r></w:ins>'
            f'<w:del w:id="2" w:author="审阅者" w:date="2026-12-09T10:01:00Z">'
            f'<w:r><w:delText>冗余词</w:delText></w:r></w:del>'
            f'</w:p></w:body></w:document>'
        )
        comments_xml = (
            f'<w:comments xmlns:w="{w}">'
            f'<w:comment w:id="0" w:author="Reviewer" w:date="2026-12-09T09:00:00Z">'
            f'<w:p><w:r><w:t>请替换“原地”</w:t></w:r></w:p>'
            f'</w:comment></w:comments>'
        )
        with tempfile.TemporaryDirectory() as temp:
            temp = Path(temp)
            docx_path = temp / 'annotated.docx'
            out_md = temp / 'comments.md'
            with zipfile.ZipFile(docx_path, 'w') as z:
                z.writestr('word/document.xml', doc_xml)
                z.writestr('word/comments.xml', comments_xml)

            data = extract_comments_and_revisions(str(docx_path))
            self.assertEqual(len(data['comments']), 1)
            self.assertIn('前文[[原地]]修改。', data['comments'][0]['anchors'][0][1])
            self.assertEqual(data['insertions'][0]['text'], '补充说明')
            self.assertEqual(data['deletions'][0]['text'], '冗余词')

            res = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/extract_comments.py'),
                 str(docx_path), '--output', str(out_md)],
                capture_output=True, encoding='utf-8',
            )
            self.assertEqual(res.returncode, 0, res.stderr)
            md_text = out_md.read_text(encoding='utf-8')
            self.assertIn('请替换“原地”', md_text)
            self.assertIn('[[原地]]', md_text)

    def test_word_layout_engine_utilities(self):
        doc = Document()
        tmpl = OxmlElement('w:tbl')
        tr = OxmlElement('w:tr')
        tc = OxmlElement('w:tc')
        tr.append(tc)
        tmpl.append(tr)

        code_tbl = make_code_box(doc, tmpl, '// full comment\nint x = 1; // tail\n')
        self.assertEqual(code_tbl.findall('.//' + qn('w:keepNext')), [])
        first_p = code_tbl.find('.//' + qn('w:tc') + '/' + qn('w:p'))
        color_el = first_p.find('.//' + qn('w:color'))
        self.assertIsNotNone(color_el)
        self.assertEqual(color_el.get(qn('w:val')), '595959')

        omath_p = build_display_omath_para(r'\frac{a \times b}{c} \approx 50\% \text{ hit}')
        self.assertIsNotNone(omath_p.find('.//{http://schemas.openxmlformats.org/officeDocument/2006/math}oMathPara'))
        self.assertIsNotNone(omath_p.find('.//{http://schemas.openxmlformats.org/officeDocument/2006/math}f'))

        self.assertEqual(bind_numeric_units('读取 2048 B 耗时 15 ms，带宽 2.5 GB/s'),
                         '读取 2048\u00A0B 耗时 15\u00A0ms，带宽 2.5\u00A0GB/s')

        data_tbl = build_data_table(doc, None, [['项目', '值'], ['A<br>B', '10']])
        self.assertIsNotNone(data_tbl.find('.//' + qn('w:tblHeader')))
        self.assertEqual(len(data_tbl.findall('.//' + qn('w:cantSplit'))), 2)
        row0_p = data_tbl.findall('.//' + qn('w:tr'))[0].find('.//' + qn('w:p'))
        self.assertIsNotNone(row0_p.find('.//' + qn('w:keepNext')))
        row1_p = data_tbl.findall('.//' + qn('w:tr'))[1].find('.//' + qn('w:p'))
        self.assertIsNone(row1_p.find('.//' + qn('w:keepNext')))

        with tempfile.TemporaryDirectory() as temp:
            docx_path = Path(temp) / 'compat_and_comments.docx'
            doc.save(docx_path)
            w = 'http://schemas.openxmlformats.org/wordprocessingml/2006/main'
            settings_xml = (
                f'<w:settings xmlns:w="{w}"><w:compat>'
                f'<w:doNotBreakWrappedTables/>'
                f'<w:useWord2002TableStyleRules/>'
                f'<w:compatSetting w:name="compatibilityMode" '
                f'w:uri="http://schemas.microsoft.com/office/word" w:val="11"/>'
                f'</w:compat><w:uiCompat97To2003/></w:settings>'
            )
            doc_xml = (
                f'<w:document xmlns:w="{w}"><w:body>'
                f'<w:p><w:commentRangeStart w:id="0"/><w:r><w:t>正文</w:t></w:r>'
                f'<w:commentRangeEnd w:id="0"/><w:r><w:commentReference w:id="0"/></w:r></w:p>'
                f'</w:body></w:document>'
            )
            with zipfile.ZipFile(docx_path, 'w') as z:
                z.writestr('word/settings.xml', settings_xml)
                z.writestr('word/document.xml', doc_xml)
                z.writestr('word/comments.xml', f'<w:comments xmlns:w="{w}"/>')
                z.writestr('[Content_Types].xml',
                           '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                           '<Override PartName="/word/comments.xml" ContentType="x"/></Types>')
                z.writestr('word/_rels/document.xml.rels',
                           '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                           '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/comments" Target="comments.xml"/></Relationships>')

            upgrade_compatibility_settings(str(docx_path))
            strip_comments_from_docx(str(docx_path))

            with zipfile.ZipFile(docx_path, 'r') as z:
                self.assertNotIn('word/comments.xml', z.namelist())
                new_settings = z.read('word/settings.xml').decode('utf-8')
                self.assertIn('w:val="15"', new_settings)
                self.assertNotIn('doNotBreakWrappedTables', new_settings)
                self.assertNotIn('uiCompat97To2003', new_settings)
                new_doc = z.read('word/document.xml').decode('utf-8')
                self.assertNotIn('commentRangeStart', new_doc)
                self.assertNotIn('commentReference', new_doc)

    def test_check_layout_new_checks(self):
        with tempfile.TemporaryDirectory() as temp:
            docx_path = Path(temp) / 'layout_checks.docx'
            doc = Document()
            p1 = doc.add_paragraph()
            r1 = p1.add_run('价格 $100 或命令 $ make 正常，但公式 $x = y + 1$ 属于未渲染泄露。')
            r1.font.name = 'Times New Roman'

            p2 = doc.add_paragraph()
            r2a = p2.add_run('这里使用 ')
            r2a.font.name = 'Times New Roman'
            r2b = p2.add_run('checksum')
            r2b.font.name = 'Consolas'
            r2c = p2.add_run(' 与 ')
            r2c.font.name = 'Times New Roman'
            r2d = p2.add_run('checksum')
            r2d.font.name = 'Times New Roman'

            doc.save(docx_path)
            import io
            from contextlib import redirect_stdout
            buf = io.StringIO()
            with redirect_stdout(buf):
                ok = check_word_layout(str(docx_path))
            out = buf.getvalue()
            self.assertFalse(ok)
            self.assertIn('$x = y + 1$', out)
            self.assertNotIn('$100', out)
            self.assertIn("英文单词 'checksum'", out)

            fail_cli = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/check_layout.py'), str(docx_path)],
                capture_output=True, encoding='utf-8',
            )
            self.assertEqual(fail_cli.returncode, 1)

            pass_docx = Path(temp) / 'layout_pass.docx'
            pdoc = Document()
            pr = pdoc.add_paragraph()
            rr = pr.add_run('正常段落内容。')
            rr.font.name = 'Times New Roman'
            pdoc.save(pass_docx)
            pass_cli = subprocess.run(
                [sys.executable, str(ROOT / 'scripts/check_layout.py'), str(pass_docx)],
                capture_output=True, encoding='utf-8',
            )
            self.assertEqual(pass_cli.returncode, 0, pass_cli.stdout)


if __name__ == '__main__':
    unittest.main()
