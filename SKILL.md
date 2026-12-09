---
name: chinese-report-polishing
description: 撰写或审改中文理工科实验报告，核对任务与代码事实，依次审核结构、冗余、逻辑、句法、自然段和图文关系。Word 排版按需启用。
---

# 中文实验报告语言审改

使用客观、准确的技术语言。只读本技能及参考材料；修改报告和审核工作区文件。

## 启动

1. 启动多线程审改：主线程负责调度，复用一名撰改者，每轮新建当前工序的审核者。按 [角色及文件协议](references/architecture.md) 分工，主线程不撰改正文；需要绘制或修改插图时，单独派发绘图子线程按 [图文重复](references/taxonomy_stage6_visuals.md) 中的“配图设计”执行，出图后直接查看图片核验。
2. 定位实验指导书、代码或补丁、运行数据及已有文稿。缺少核验所需的指导书或代码材料时，向用户索取路径，补齐后继续。
3. 创建 `.polish_workspace/`，准备 `task_spec.md`，保存撰改者会话标识。撰改者读取原始材料，按 [写作规范](references/writer_guide.md) 建立任务覆盖表和 [统一段落表](references/paragraph_review.md)，再撰写或载入初稿。
4. 用户未说明排版需求时，询问是否启用 Word 排版；未确认则仅审改语言。排版在六道工序完成后按 [Word 排版规范](references/rules_word_typesetting.md) 执行。

## 六道审核工序

按下表顺序审核，使用 [子线程派发模板](references/reviewer_prompt.md)。错误类别见 [语言错误分类](references/error_taxonomy.md)。

| 工序 | 范围及手册 | 扫描参数 | 通过标记 |
| --- | --- | --- | --- |
| 1 | [宏观结构](references/taxonomy_stage1_structure.md)：第1～3类、任务覆盖 | `structure` | `STAGE_1_PASSED` |
| 2 | [信息冗余](references/taxonomy_stage2_redundancy.md)：第4～6类 | `redundancy` | `STAGE_2_PASSED` |
| 3 | [段落逻辑](references/taxonomy_stage3_logic.md)：第9～10类 | `logic` | `STAGE_3_PASSED` |
| 4 | [句法词法](references/taxonomy_stage4_syntax.md)：第11～15类 | `syntax` | `STAGE_4_PASSED` |
| 5 | [自然段结构](references/taxonomy_stage5_paragraphs.md)：段落中心、边界及全文组织 | `paragraphs`（仅提取） | `STAGE_5_PASSED` |
| 6 | [图文重复](references/taxonomy_stage6_visuals.md)：第7～8类 | `visuals` | `STAGE_6_PASSED` / `STAGE_6_SKIPPED` |

每轮提取当前正文并扫描：

```text
python scripts/check_prose.py <文稿> --extract .polish_workspace/draft_view.md --stage <扫描参数> > .polish_workspace/prose_scan.txt
```

`.docx` 默认从第二页扫描；检查全文时加 `--include-cover`。将原文、任务覆盖表与统一段落表、扫描结果、当前手册及冻结清单交给审核者。结合上下文核实扫描候选。

- 工序一直接核对原始指导书、代码与正文。
- 工序四保存改写前副本，用 `--check --compare-to <副本>` 复检句长；个别例外交审核者确认 `LENGTH_EXCEPTION`，再按确认分句复检。
- 工序五连读最新全文，核验[统一段落表](references/paragraph_review.md)。
- 工序六加 `--visual-assets .polish_workspace/visual_assets` 导出图片，查看实际图表；材料未齐时补齐重跑。

未通过时，由撰改者处理批注、同步正文、任务覆盖表与统一段落表，再新建审核者复审。同一位置两轮分歧未解时按冻结协议交人工裁决。后续修改影响已通过项目时，返回相关工序复审。正文定稿后、排版前，若需帮助读者理解关键代码，可按需补充简短的单行注释，只说明意图和边界条件。交付报告时列出冻结项及用户后续填写项。

## 按批注继续修改

用户交付带批注或修订标记的 `.docx` 要求继续修改时，不必重跑全部六道工序，按以下流程定向复审；首次或阶段性交付 `.docx` 时，主动告知用户：后续如需修改，可直接在 Word 中添加批注或开启修订后再发回。

1. 使用[批注提取脚本](scripts/extract_comments.py)提取批注与修订标记：
   ```text
   python scripts/extract_comments.py <文稿>
   ```
2. 由撰改者逐条处理批注，并排查全文是否存在同类问题。
3. 改稿后运行完整静态扫描（[正文扫描脚本](scripts/check_prose.py)的 `syntax`、`redundancy` 与[排版检查脚本](scripts/check_layout.py)），按本次修改涉及的问题类别新建对应工序的审核者复审，不合并为单一通用审核者。
