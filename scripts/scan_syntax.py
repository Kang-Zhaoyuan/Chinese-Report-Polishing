#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
工序四专职扫描器：句法词法扫描 (scan_syntax.py)
配合角色：【句法词法审核者】（负责第 11～15 类错误，专职“抠字句与段落颗粒度”）

输出线索：
1. 第 11 类：人工智能过拟合词汇与欧化翻译腔（覆盖标题、正文及数据表格单元格）；
2. 第 11 类：“性”字单字独立扫描（排除性能、性质，排查无物理机理支撑的形容词名词化套话）；
3. 第 12 类：主语使用异常（伪拟人主语、第一人称泄露、同段 >= 3 次高频重复词）；
4. 第 13 类：标点间超过15个阅读单位的超长单句；
5. 第 14 类：自然语言算术与中文数字参数；
6. 第 15 类：复合分支未拆分（字数 >= 220 且含多项复杂分支的实心长段）。
"""

import re
import sys
if sys.platform == 'win32' and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
        sys.stderr.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass
import os
from doc_parser import load_document_items, iter_clean_items, is_heading_item
from prose_metrics import reading_length, split_clauses, split_sentences

AI_OVERFIT_WORDS = [
    # 软件工程与智能体行话迁移词
    '唯一基线', '基线', '探针', '快照', '证据链', '证据', '门禁', '夹具',
    '校验哈希值', '哈希', '冒烟', '烟测', '可追溯备份', '可追溯', '最小改动',
    '全量', 'dry-run', '实测', '验收矩阵', '兜底', '收口', '口径', '透传', '落盘',
    # 绝对化与情绪化修饰词
    '极限', '显著提升', '至关重要', '深远影响', '极其复杂', '不容忽视', '前所未有',
    # 商业与公文空洞动词/名词
    '赋能', '助力', '打造', '闭环', '抓手', '沉淀', '协同', '重塑', '解构', '升华',
    # 机械过渡与顺从套话
    '你说得对', '诚然', '综上所述', '总而言之', '由此可见', '值得注意的是',
    '不可否认的是', '显而易见', '不难发现',
    '耦', '拓扑', '流形', '凝聚', '锐度', '视阈', '退化',
    '机理', '机制', '本质', '范式', '跃迁', '天花板', '底座', '演进',
    '物理', '动态', '显式', '隐式', '核心', '关键', '典型', '代表性',
    '细粒度', '多维',
    '契约', '缩容', '扩容', '原地', '窃取', '语料', '句柄',
    '顺利完成', '圆满完成', '无缝', '极致', '全方位', '推高', '拉低',
]  # 注：所有“{形容词}性”抽象套话由独立单字扫描函数全面覆盖

SYNTAX_PATTERNS = [
    (
        '第 11 类：欧化翻译腔与公文套话句式',
        r'不仅.*?而且|一方面.*?另一方面|基于.*?而言|在.*?的背景下|'
        r'从.*?的(?:角度|维度|层面)来看|扮演着.*?的角色|发挥着.*?的作用|'
        r'提供了.*?的(?:支撑|保障)|实现了.*?的(?:跨越|突破|闭环)|'
        r'构建[^。！？；\n]*?(?:体系|闭环|生态|格局)|'
        r'推动[^。！？；\n]*?从[^。！？；\n]*?向[^。！？；\n]*?演进|'
        r'围绕这一[^，。；！？\n]*|'
        r'确立(?:了)?[^。！？；\n]*?(?:评测机制|诊断标准)|'
        r'在[^，。；！？\n]+?(?:层面|维度)|'
        r'约束[^，。；！？\n]*?积累|'
        r'抑制[^，。；！？\n]*?历史[^，。；！？\n]*?遗忘'
    ),
    (
        '第 11 类：空洞的“{形容词}性”评价与归因套话',
        r'(?:提高|提升|增强|保证|保障|确保|体现|展现|兼顾|具备|具有)(?:了)?[^，。；]{0,10}的?'
        r'(?:鲁棒|健壮|灵活|扩展|可扩展|优越|先进|便捷|易用|全面|科学|规范|严密|适应|通用)性|'
        r'(?:鲁棒|健壮|灵活|可扩展|优越|先进|便捷|易用)性(?:得到|获得|显著|大幅)?(?:提升|提高|增强|保证)'
    ),
    (
        '第 12 类：伪拟人主语嫌疑（无生命名词充当人类决策主语，应删去主语）',
        r'(?:^|[，。；：]\s*)(?:本|该|此次)?(?:实验|报告|本文|本节|本研究|本小节|方案)'
        r'(?:进一步|首先|随后|最终|因此|遂)?'
        r'(?:选择|选用|选取|决定|考虑|认为|意识到|注意到|推断|猜测|倾向于|试图|尝试|打算)'
    ),
    (
        '第 12 类：第一人称主语泄露（严禁出现第一人称）',
        r'我们|笔者|本人|(?<![A-Za-z])我(?:在|通过|使用|选择|发现|将|对|认为|编写|实现|测试)'
    ),
    (
        '第 14 类：自然语言算术或中文数字参数（应改写为数学公式或阿拉伯数字）',
        r'\d+\s*除以\s*\d+(?:\s*余\s*\d+)?|'
        r'由[^，。；]{1,15}(?:速度|时间|耗时|大小|边长|长度|维度|结果|电压|电流|功率|幅值|频率|带宽|增益|均值|方差|时延|点数|品质因数)(?:除以|乘以|加上|减去)[^，。；]{1,15}|'
        r'乘以\s*[A-Za-z0-9_]+\s*再加|'
        r'(?:20|10)\s*乘以[^，。；]{0,12}对数|'
        r'1\s*除以\s*2\s*[πpi]*\s*[RCLf√]+|'
        r'两个序列长度之和减(?:一|1)|'
        r'最大包络(?:电压|幅值)(?:减去|与)最小包络(?:电压|幅值)|'
        r'(?:本振频率|载波频率)(?:减去|加上|与)(?:信号频率|本振频率)(?:之差|之和)|'
        r'(?:将|把)(?:零|一|二|三|四|五|六|七|八|九|十)(?:填入|写入|赋给|设为)'
    ),
    (
        '第 12 类：非人主体搭配人类职责动词',
        r'承担[^，。；]{0,12}(?:任务|职责|角色)|负责[^，。；]{0,12}(?:工作|任务|职责)|肩负'
    ),
    (
        '第 12 类：介词短语悬垂导致缺主语（“在……时/中/后，由……”）',
        r'(?:^|[。；！？]\s*)在[^，。；]{1,20}(?:时|中|后)[，,]\s*由'
    ),
    (
        '第 11 类：不及物动词误带宾语（“递增/递减”误作及物动词）',
        r'(?:递减|递增)[^，。；\s]{1,12}(?:的|计数|值|量|指针|序号|[A-Za-z_][A-Za-z0-9_]*)|(?:递减|递增)被[^，。；]{1,10}'
    ),
    (
        '第 12 类：指代模糊的句首承接词（“在此之后/基于此”）',
        r'(?:^|[，。；]\s*)(?:在此之后|基于此)'
    ),
]

# 跨学科通用高频监控词表（覆盖计算机系统、计算机网络、通信电子电路、数字信号处理、随机信号）
TRACKED_REPEAT_WORDS = [
    # 通用与计算机体系结构
    '程序', '实验', '代码', '函数', '系统', '模块', '过程', '结果', '数据', '测试',
    '线程', '进程', '矩阵', '模型', '内存', '缓存', '指令', '平均', '时间', '性能',
    # 计算机网络
    '报文', '数据包', '分组', '节点', '路由', '协议', '连接', '端口', '链路', '信道', '时延', '丢包',
    # 通信电子电路（高频电子线路）
    '电路', '电压', '电流', '电阻', '电容', '电感', '频率', '幅值', '相位', '波形',
    '增益', '放大器', '振荡器', '谐振', '回路', '选频', '通频带', '品质因数', '静态工作点',
    '载波', '本振', '中频', '包络', '调制', '解调', '调幅', '调频', '检波', '混频', '鉴频', '锁相环', '失真',
    # 数字信号处理（DSP）与随机信号分析
    '信号', '序列', '离散', '采样', '抽样', '卷积', '变换', '频域', '时域', '频谱',
    '滤波器', '通带', '阻带', '过渡带', '阶数', '窗函数', '主瓣', '旁瓣', '量化',
    '噪声', '均值', '方差', '自相关', '功率谱', '谱密度', '分布', '信噪比', '误码率',
    # 高频介词与功能动词
    '在', '通过', '使用', '采用', '进行', '实现', '计算', '完成', '测量', '观察'
]

EXCLUDE_XING_WORDS = {'性能', '性质'}
XING_STOP_CHARS = set('，。；：、！？（）() \t\n\r的了与和及在或从为更很最于以对使让把被向其该本此')


def find_xing_words(text):
    """
    单字独立扫描“性”字，提取抽象形容词名词化候选词。
    使用简单扫描和 if 语句：
    1. 若未包含“性”字，直接返回空列表；
    2. 遍历“性”字位置，若紧随其后为“能”或“质”（如“性能”、“性质”），直接跳过；
    3. 向前截取词素（最多 4 字符），若遇标点、介词或白名单词则过滤。
    """
    if '性' not in text:
        return []

    hits = []
    for i, ch in enumerate(text):
        if ch != '性':
            continue

        # 简单 if 判断：若后面跟着“能”或“质”（如“性能”、“性质”），直接跳过
        if i + 1 < len(text) and text[i + 1] in ('能', '质'):
            continue

        # 向前截取词素（最多 4 个汉字字符，遇到标点或停顿虚词停下）
        start = i
        while start > 0 and (i - start) < 4:
            prev_ch = text[start - 1]
            if prev_ch in XING_STOP_CHARS or not ('\u4e00' <= prev_ch <= '\u9fff'):
                break
            start -= 1

        word = text[start:i + 1]
        if word in EXCLUDE_XING_WORDS or not word:
            continue

        hits.append(word)

    return list(dict.fromkeys(hits))


def measure_clause_length(clause):
    """
    计算分句的阅读长度：
    普通英文单词或数字计1，中文字符各计1；代码、路径及标点空白排除。
    """
    return reading_length(clause)


_SUBJECT_CLAUSE_RE = re.compile(
    r'^(函数|程序)(?![的知名体指针参数返回值调用地址入口实现定义声明原型内部末尾结束代码边界中内里上下前后时处间外，。；、：）)\s])'
)
_FORMULA_CONNECTORS = (
    '解决方法是', '针对这一问题', '解决这一问题', '解决该问题',
    '具体做法是', '改进方法是', '优化方法是',
)


def _find_adjacent_subject_repeats(text):
    """检测同一句内或相邻两句间连续以泛化名词“函数/程序”作主语的情况。"""
    cleaned = re.sub(r'`+[^`\n]+`+', '\ue002', text)
    sentences = split_sentences(cleaned)
    sent_subjects = []
    for sent in sentences:
        subjs = []
        for clause in re.split(r'[，,；;：:]', sent):
            c = clause.strip()
            m = _SUBJECT_CLAUSE_RE.match(c)
            if m:
                subjs.append(m.group(1))
        sent_subjects.append(subjs)

    hits = []
    seen_subj = set()
    for idx, subjs in enumerate(sent_subjects):
        for subj in ('函数', '程序'):
            if subj in seen_subj:
                continue
            if subjs.count(subj) >= 2:
                hits.append((subj, sentences[idx]))
                seen_subj.add(subj)
            elif idx + 1 < len(sent_subjects) and subj in subjs and subj in sent_subjects[idx + 1]:
                hits.append((subj, f"{sentences[idx]}。{sentences[idx + 1]}"))
                seen_subj.add(subj)
    return hits


def _find_templated_openers(section_paras):
    """检测同一小节内连续 >= 3 个正文段落共享 4 字以上开头或重复套语连接词。"""
    hits = []
    covered_ranges = set()
    n = len(section_paras)
    i = 0
    while i < n:
        p_text = section_paras[i][1].strip()
        prefix = p_text[:4]
        if len(prefix) < 4:
            i += 1
            continue
        j = i + 1
        while j < n and section_paras[j][1].strip()[:4] == prefix:
            j += 1
        if j - i >= 3:
            texts = [section_paras[k][1].strip() for k in range(i, j)]
            common_len = 4
            min_len = min(len(t) for t in texts)
            while common_len < min_len and len({t[common_len] for t in texts}) == 1:
                common_len += 1
            common = texts[0][:common_len]
            loc_range = (section_paras[i][0], section_paras[j - 1][0])
            covered_ranges.add(loc_range)
            hits.append((loc_range[0], loc_range[1], f"连续 {j - i} 段以“{common}”开头", texts[0]))
        i = j

    for conn in _FORMULA_CONNECTORS:
        i = 0
        while i < n:
            if conn not in section_paras[i][1]:
                i += 1
                continue
            j = i + 1
            while j < n and conn in section_paras[j][1]:
                j += 1
            if j - i >= 3:
                loc_range = (section_paras[i][0], section_paras[j - 1][0])
                if loc_range not in covered_ranges:
                    hits.append((loc_range[0], loc_range[1], f"连续 {j - i} 段重复“{conn}”", section_paras[i][1].strip()))
            i = j

    return hits


def scan_syntax(items, max_clause_len=15, repeat_threshold=3, min_collapsed_len=220):
    long_clauses = []
    repeat_issues = []
    word_and_syntax_hits = []
    xing_hits = []
    collapsed_paras = []
    adjacent_subject_repeats = []
    templated_openers = []
    section_paras = []

    for loc_id, text, kind in iter_clean_items(items):
        is_heading = is_heading_item(text, kind)

        hit_words = [w for w in AI_OVERFIT_WORDS if w in text]
        if hit_words:
            word_and_syntax_hits.append((loc_id, '第 11 类：AI 过拟合词汇', f"命中词汇: {hit_words}", text))

        # 第 11 类：“性”字单字独立扫描（排除性能、性质，排查无机理支撑的形容词名词化套话）
        xing_words = find_xing_words(text)
        if xing_words:
            xing_hits.append((loc_id, xing_words, text))

        # 第 11、12、14 类正则模式检查
        for cat_name, pat in SYNTAX_PATTERNS:
            if is_heading and not cat_name.startswith('第 11 类'):
                continue
            m = re.search(pat, text)
            if m:
                word_and_syntax_hits.append((loc_id, cat_name, f"命中片段: “{m.group(0).strip()}”", text))

        if is_heading:
            if section_paras:
                templated_openers.extend(_find_templated_openers(section_paras))
                section_paras = []
            continue

        if kind == 'p' and len(text.strip()) >= 8:
            section_paras.append((loc_id, text))

        for subj, snippet in _find_adjacent_subject_repeats(text):
            adjacent_subject_repeats.append((loc_id, subj, snippet))

        # 1. 第 13 类：超长单句检查
        clauses = split_clauses(text)
        for c in clauses:
            if not re.search(r'[\u3400-\u4dbf\u4e00-\u9fff]', c):
                continue
            c_len = measure_clause_length(c)
            if c_len > max_clause_len:
                long_clauses.append((loc_id, c_len, c))

        # 2. 第 12 类：同段高频重复词检查（长度 >= 30 字的自然段）
        if len(text) >= 30:
            found_repeats = []
            for w in TRACKED_REPEAT_WORDS:
                if w == '在':
                    count = len(re.findall(r'(?:^|[，。；\s])在', text))
                else:
                    count = text.count(w)
                if count >= repeat_threshold:
                    found_repeats.append(f"“{w}”({count}次)")
            if found_repeats:
                repeat_issues.append((loc_id, ', '.join(found_repeats), text))

        # 5. 第 15 类：复合分支未拆分长段落（6 行/220 字以上且内含序列标记）
        if len(text) >= min_collapsed_len:
            has_branches = (
                bool(re.search(r'(?:第一|首先).*?(?:第二|其次)', text))
                or bool(re.search(r'阶段一.*?阶段二', text))
                or bool(re.search(r'\(1\).*?\(2\)', text))
                or bool(re.search(r'\(a\).*?\(b\)', text))
            )
            if has_branches:
                collapsed_paras.append((loc_id, len(text), text))

    if section_paras:
        templated_openers.extend(_find_templated_openers(section_paras))

    return {
        'max_clause_len': max_clause_len,
        'repeat_threshold': repeat_threshold,
        'long_clauses': long_clauses,
        'repeat_issues': repeat_issues,
        'word_and_syntax_hits': word_and_syntax_hits,
        'xing_hits': xing_hits,
        'collapsed_paras': collapsed_paras,
        'adjacent_subject_repeats': adjacent_subject_repeats,
        'templated_openers': templated_openers,
    }


def print_syntax_report(res, src_name):
    print(f"=== [工序四：句法词法审核] 静态扫描线索: {src_name} ===")
    print("说明：本报告仅供【句法词法审核者】参考，聚焦第 11～15 类问题。\n")

    print(f"[1. 第 13 类：超过 {res['max_clause_len']} 阅读单位的分句（须改写）] ({len(res['long_clauses'])} 处)")
    for loc_id, c_len, c_text in res['long_clauses']:
        print(f"  - 位置 {loc_id} (长度 {c_len}): 「{c_text}」")
    if not res['long_clauses']:
        print("  - 无")

    print(f"\n[2. 第 12 类：同段高频重复词 (单段 >= {res['repeat_threshold']} 次)] ({len(res['repeat_issues'])} 处)")
    for loc_id, rep_info, p_text in res['repeat_issues']:
        preview = p_text if len(p_text) <= 80 else p_text[:77] + '...'
        print(f"  - 位置 {loc_id} [{rep_info}]: {preview}")
    if not res['repeat_issues']:
        print("  - 无")

    print(f"\n[3. 第 11、12、14 类：高危词汇、伪拟人主语与自然语言算术] ({len(res['word_and_syntax_hits'])} 处)")
    for loc_id, cat, detail, p_text in res['word_and_syntax_hits']:
        preview = p_text if len(p_text) <= 85 else p_text[:82] + '...'
        print(f"  - 位置 {loc_id} [{cat}] {detail}\n    上下文: {preview}")
    if not res['word_and_syntax_hits']:
        print("  - 无")

    print(f"\n[4. 第 11 类：“性”字单字独立扫描 (排查无机理支撑的抽象套话)] ({len(res['xing_hits'])} 处)")
    print("  说明：已排除“性能”、“性质”等具象名词。请审核者核查命中的抽象词是否缺乏物理机理或实测数据支撑；专业技术术语（如空间局部性、非线性）可予保留。")
    for loc_id, words, p_text in res['xing_hits']:
        preview = p_text if len(p_text) <= 85 else p_text[:82] + '...'
        print(f"  - 位置 {loc_id} 命中词: {words}\n    上下文: {preview}")
    if not res['xing_hits']:
        print("  - 无")

    print(f"\n[5. 第 15 类：复合分支未拆分长段落候选 (字数 >= 220 且含多项分支)] ({len(res['collapsed_paras'])} 处)")
    print("  说明：仅供切分参考。遵循柔性分寸：不强求标点划一，且允许全文保留 1 个左右紧凑大段。")
    for loc_id, p_len, p_text in res['collapsed_paras']:
        preview = p_text if len(p_text) <= 85 else p_text[:82] + '...'
        print(f"  - 位置 {loc_id} (字数 {p_len}): {preview}")
    if not res['collapsed_paras']:
        print("  - 无")

    adj_repeats = res.get('adjacent_subject_repeats', [])
    print(f"\n[6. 第 12 类线索：相邻分句/邻句重复泛化主语（“函数/程序”）] ({len(adj_repeats)} 处)")
    for loc_id, subj, snippet in adj_repeats:
        preview = snippet if len(snippet) <= 85 else snippet[:82] + '...'
        print(f"  - 位置 {loc_id} [主语“{subj}”连续复现]: {preview}")
    if not adj_repeats:
        print("  - 无")

    openers = res.get('templated_openers', [])
    print(f"\n[7. 第 11 类线索：同节连续段落模板化起首或套语复现] ({len(openers)} 处)")
    for start_loc, end_loc, desc, preview_text in openers:
        preview = preview_text if len(preview_text) <= 65 else preview_text[:62] + '...'
        print(f"  - 位置 {start_loc}~{end_loc} [{desc}]: {preview}")
    if not openers:
        print("  - 无")



if __name__ == '__main__':
    if len(sys.argv) < 2:
        print("用法: python scan_syntax.py <文稿路径>")
        sys.exit(1)
    items = load_document_items(sys.argv[1], skip_first_page=True)
    print_syntax_report(scan_syntax(items), os.path.basename(sys.argv[1]))
