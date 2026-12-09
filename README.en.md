[简体中文](README.md) | **English**

# Chinese-Report-Polishing

![Report review architecture](assets/architecture.en.png)

Draft and revise Chinese lab reports in science and engineering through six review stages: overall structure, redundant information, paragraph logic, syntax and wording, paragraph organization, and redundancy between prose and figures or tables. Word formatting is optional and disabled by default.

## Usage

Install the skill by asking your agent:

> Please install this skill: https://github.com/Kang-Zhaoyuan/Chinese-Report-Polishing.git

Prepare the lab instructions, source code or patch, run data, and an existing draft, then provide their paths:

> Use the chinese-report-polishing skill for my lab report. Instructions: …; code or patch: …; run data: …; draft: …. If no draft is available, write one from scratch.

Specify whether you need Word formatting. For follow-up revisions, add comments or tracked changes directly in the `.docx` and send it back.

## Files

- [SKILL.md](SKILL.md): startup instructions and the six review stages.
- [Roles and file protocol](references/architecture.md): responsibilities, requirement coverage, review comments, and dispute handling.
- [Writing guidelines](references/writer_guide.md) and [unified paragraph map](references/paragraph_review.md).
- [Review taxonomy](references/error_taxonomy.md) and [agent task templates](references/reviewer_prompt.md).
- [Classic examples](references/classic_critiques.md) and [examples with local context](references/contextual_critiques.md).
- [Word formatting guidelines](references/rules_word_typesetting.md).
- [Text extraction and scanning](scripts/check_prose.py), [Comment extraction](scripts/extract_comments.py), [Word layout engine](scripts/word_layout_engine.py), and [layout checks](scripts/check_layout.py).
