# 子线程派发模板

复用撰改者；每轮新建当前工序的审核者。派发时合并通用输入、当前工序模板及对应的手册路径和案例编号，不只发送角色模板。

## 通用审核输入与输出

向各审核者传入任务要求、代码及日志路径、最新原文 `{draft_path}`、`draft_view.md`、`requirements_map.md`、`paragraph_map.md`、当前工序手册及冻结清单。工序一另传原始指导书 `{spec_path}`；有扫描器的工序传入 `prose_scan.txt`。读取指定案例的完整小节，包含局部上下文、原文、批注和修改后文本；以当前实验材料核实事实，不照搬案例中的实现。

| 工序 | 手册 | 案例 |
| --- | --- | --- |
| 1 | [宏观结构](taxonomy_stage1_structure.md) | [经典案例](classic_critiques.md) 七 |
| 2 | [信息冗余](taxonomy_stage2_redundancy.md) | [局部上下文案例](contextual_critiques.md) 一、二 |
| 3 | [段落逻辑](taxonomy_stage3_logic.md) | [局部上下文案例](contextual_critiques.md) 一至四；[经典案例](classic_critiques.md) 六 |
| 4 | [句法词法](taxonomy_stage4_syntax.md) | [局部上下文案例](contextual_critiques.md) 三；[经典案例](classic_critiques.md) 三、五 |
| 5 | [自然段结构](taxonomy_stage5_paragraphs.md) | [局部上下文案例](contextual_critiques.md) 一至四 |
| 6 | [图文重复](taxonomy_stage6_visuals.md) | [经典案例](classic_critiques.md) 四 |

审核者只读原文及任务覆盖表与统一段落表，按 [角色及文件协议](architecture.md) 将四字段批注写入 `review_stage{S}_r{R}.md`。定位具体问题词句，交代理解所需的局部上下文；跨段问题同时列出关联位置。跳过冻结项；无未冻结问题时写入当前 `STAGE_{S}_PASSED`。工序六的跳过与材料未齐状态按专属手册处理。

## 模板零：撰改者开局

```text
根据原始指导书、用户要求、代码和日志撰写或修改 {draft_path}。
读取 references/writer_guide.md，按 references/architecture.md 建立任务覆盖表，按 references/paragraph_review.md 建立统一段落表。
完成正文后同步任务覆盖表与统一段落表，将覆盖项标为待核验，交付审核。不处理未启用的排版。
```

## 模板一：宏观结构审核

```text
直接读取原始指导书 {spec_path}、相关代码、正文及任务覆盖表，按工序一手册核验要求及对应位置，检查漏项。
只审查第1～3类。覆盖问题引用要求编号；漏项引用原始要求及补入位置。
输出 review_stage1_r{R}.md；通过写 STAGE_1_PASSED。
```

## 模板二：信息冗余审核

```text
按工序二手册审查第4～6类。结合任务要求判断受众已知信息。
逐段核对中心及各句贡献，检查段末声明、重复解释及跨段重复。结合上下文处理扫描候选，不按关键词机械删除。
输出 review_stage2_r{R}.md；通过写 STAGE_2_PASSED。
```

## 模板三：段落逻辑审核

```text
按工序三手册审查第9～10类。核对因果机制、主体、条件及句间关系。
先判断信息顺序和必要前提，再决定是否调整连接词。不要以连接词有无判定逻辑是否成立。
输出 review_stage3_r{R}.md；通过写 STAGE_3_PASSED。
```

## 模板四：句法词法审核

```text
按工序四手册审查第11～15类，处理用词、主语、句长、算式和复合长段。
分句最多15阅读单位。超限交撰改者改写，用 --check --compare-to <改写前副本> 复检。
确实无法压缩时，核对尝试及理由，在意见中登记 LENGTH_EXCEPTION、位置、原分句和依据。
输出 review_stage4_r{R}.md；通过写 STAGE_4_PASSED，个别例外列于标记之前。
```

## 模板五：自然段结构审核

```text
句法修改完成后，按工序五手册核对最新全文与统一段落表。
检查各段中心、各句贡献、段落边界及全文顺序，定位跨段重复、指代不清和术语漂移。
给出具体的删句、移位、拆分或合并位置。技术疑点交回相关工序，不重复词表、句长及图文扫描。
输出 review_stage5_r{R}.md；通过写 STAGE_5_PASSED。
```

## 模板六：图文重复审核

```text
按工序六手册审查第7～8类，读取实际图表或逐页渲染图。
将图表、图题及相邻正文作为一组，检查各自的信息贡献。重复问题同时定位两处。
输出 review_stage6_r{R}.md。通过写 STAGE_6_PASSED；无图表且无占位符写 STAGE_6_SKIPPED；缺少图表材料写 MATERIALS_PENDING 并注明所缺材料。
```

## 模板七：唤醒撰改者

```text
读取 review_stage{S}_r{R}.md，依据原始材料评估各条意见，修改正文并同步任务覆盖表与统一段落表。
认可时登记 ACCEPTED；违背事实或会恢复早期错误时登记 DISPUTED 及依据。同一位置两轮分歧未解时登记 HOLD_FOR_HUMAN，并报告冻结位置。
句长无法压缩时，记录原句、长度、尝试及理由，交审核者判断。收到通过意见后据审核结果登记表中状态。
回复本轮处理统计、冻结项及需返回复核的工序。
```
