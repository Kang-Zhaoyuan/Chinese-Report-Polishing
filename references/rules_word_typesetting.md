# Word 排版规范（可选插件）

用户确认启用后，在六道审核工序完成、内容定稿时执行。

## 排版参数

| 参数项 | 标准数值 / XML 属性 | 约束说明 |
| :--- | :--- | :--- |
| **页面边距** | 左边距 $1418\text{ dxa}$（$25.0\text{ mm}$），右边距 $1361\text{ dxa}$（$24.0\text{ mm}$） | 正文版心宽度为 $9127\text{ dxa}$（$161.0\text{ mm}$） |
| **容器基准宽度** | 设为 $8523\text{ dxa}$（$150.3\text{ mm} \approx 426.15\text{ pt}$） | 数据表与 1×1 代码框统一采用该宽度，左右各留 $302\text{ dxa}$ 留白 |
| **容器水平对齐** | `<w:jc w:val="center"/>`（水平居中） | 数据表与代码框均必须显式居中 |
| **大章节分页** | 核心一级大标题设置 `<w:pageBreakBefore/>` | 正则匹配 `^[一二三四五六七八九十]+、`，强制另起新页 |
| **代码单行容量** | Consolas 11pt 下安全容量为 $68$ 字符 | 长度 $\le 68$ 字符的代码行严禁非必要折行 |
| **代码跨行缩进** | 软换行符（`\x0b`）+ 挂起缩进（Hanging Indent） | 逻辑单行跨行折行时，续行对齐在首行括号或层级内侧 |
| **行尾注释对齐** | 同一代码块内自适应列垂直对齐 | 以块内最长代码自适应确定基准列，双斜杠 `//` 竖直方向严格对齐 |
| **独立长注释** | 整行 `//` 注释行 | 顶格或跟随作用域缩进，使用 `#595959` 浅灰显示，严禁向右列对齐推移 |
| **空行控制** | 代码框上不空下空；数据表与插图上下皆空 | 隔离空行统一为 $11\text{ pt}$ 独立空段落（Spacer） |
| **中西文字体** | 中文宋体；代码 Consolas 11pt；英文字符/数字/硬件缩写 Times New Roman 11pt | 严禁将 GPU、CPU、RAM 等通用缩写设为 Consolas |
| **数学公式** | Word 原生 OMML 矢量对象（`m:oMath`） | 单字母变量斜体，数字及多字母符号直立体 |

---

## 细则与示例

- [版面几何与空行](typesetting_spacing_geometry.md)：边距、容器尺寸、分页及空行。
- [代码与注释](typesetting_code_blocks.md)：跨页、折行、缩进及注释对齐。
- [字体与公式](typesetting_fonts_math.md)：字体映射及 OMML。
- [排版样例](typesetting_self_referential_case.md)：版面预览与代码样例。
- [Word 排版引擎](../scripts/word_layout_engine.py)及[排版检查脚本](../scripts/check_layout.py)。

## 交付核验

1. **静态复检**：对最终 `.docx` 运行[正文扫描脚本](../scripts/check_prose.py)（`--stage syntax --check`）与[排版检查脚本](../scripts/check_layout.py)。
2. **成图核验**：通过 Word 导出 PDF 并渲染逐页 PNG，查看封面、代码跨页、图表与公式显示是否正常。
