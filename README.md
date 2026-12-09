**简体中文** | [English](README.en.md)

# Chinese-Report-Polishing

![报告审改架构](assets/architecture.png)

撰写或审改中文理工科实验报告，依次审核宏观结构、信息冗余、段落逻辑、句法词法、自然段结构和图文重复。Word 排版可选，默认不启用。

## 使用

安装：

> 请安装技能：https://github.com/Kang-Zhaoyuan/Chinese-Report-Polishing.git

准备指导书、代码或补丁、运行数据及已有文稿，然后说明路径：

> 请使用 chinese-report-polishing 技能处理实验报告。指导书是……，代码在……，数据在……，文稿是……。没有初稿时请从零撰写。

需要 Word 排版时一并说明。后续如需继续修改，可直接在 `.docx` 中添加批注或开启修订后再发回。

## 文件

- [SKILL.md](SKILL.md)：启动步骤及六道工序。
- [角色及文件协议](references/architecture.md)：角色分工、任务覆盖表、批注和争议处理。
- [写作规范](references/writer_guide.md)及[统一段落表](references/paragraph_review.md)。
- [语言错误分类](references/error_taxonomy.md)及[子线程派发模板](references/reviewer_prompt.md)。
- [经典案例](references/classic_critiques.md)及[局部上下文案例](references/contextual_critiques.md)。
- [Word 排版规范](references/rules_word_typesetting.md)。
- [正文扫描脚本](scripts/check_prose.py)、[批注提取脚本](scripts/extract_comments.py)、[Word 排版引擎](scripts/word_layout_engine.py)及[排版检查脚本](scripts/check_layout.py)。
