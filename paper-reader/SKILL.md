---
name: paper-reader
description: Read and analyze academic PDFs, arXiv or Zotero papers. Trigger on 读论文、读一下这篇、论文笔记、分析文献 or explicit Paper Reader requests. Supports quick summaries, detailed bilingual Obsidian notes, critical review and formula extraction.
---

# Paper Reader

默认精读。快速摘要只给 3–5 句贡献、证据和限制；明确要求批判分析或抽取公式时聚焦对应内容。只在请求保存或自动任务时写入 Obsidian。批量按 Zotero 分类递归、去重、跳过已有笔记并逐篇处理。

## 取源与阅读

- 已有 PDF 直接使用。Zotero、arXiv 无本地附件时按 [Zotero 指南](references/zotero-guide.md) 获取，arXiv 用 assets/zotero_helper.py ensure-arxiv 优先取得 Zotero 当前数据目录中的 PDF。仅有 HTML 或摘要时注明版本与缺失范围。
- 精读用 python scripts/pdf_evidence.py index PAPER.pdf TEMP_DIR。index.json 标出图表候选、实验关键词命中页和高频词。用独立临时目录处理每篇 PDF。页码为物理 PDF 页，段落标记如 p6.3 是提取文本块。
- 先读摘要、标题结构、结论及实验命中页，再按章节读取相关 page-*.txt。每一关键段落记录具体主张、证据和限制，带页码或块号，合并重复段落。双栏顺序、断句、公式和附录以 PDF 视觉核对。实验字段缺失时，定向查方法、附录、补充材料与可取得的官方资料。扫描页面先 OCR 或定向视觉阅读，并注明覆盖范围。
- 每个独立数据集记录公开、私有、受限访问或未报告，以及规模、单位、训练/验证/测试划分和来源；区分总体与实验子集。记录训练设备型号、数量、显存、训练时长与超参数（若有）。单列推理设备。未知标为“未报告 / Not reported”，确认不适用才写“不适用 / Not applicable”。

## 图表与公式

- 以 PDF 图注编号与实物建立索引，人工核对索引候选、附录与跨页图。用 python scripts/pdf_evidence.py render PAPER.pdf PAGE PREVIEW.png --dpi 96 查看页面。确定完整图的范围后，用同一命令指定 --box X0 Y0 X1 Y1 --dpi 220 输出 PNG。坐标为未旋转 PDF 点；无旋转时可将预览像素乘以 72/预览 DPI。旋转页需先将视觉框换算到未旋转坐标，或使用整页降级。
- 核对最终裁图与原页的编号、所有子图、图例和坐标轴。跨页图按原顺序保留多张裁图。编号或边界无法确认时保留明确标注的整页预览，或标待核对。HTML 图片只在 PDF 不可用且同版本、图号和多面板内容都核实时采用。
- 保存时每篇论文用独立的 assets/方法名/ 目录。关键图表和公式逐项解释，其他编号条目用紧凑索引保留覆盖。图表标出页码、阅读方式与支持的结论。公式只写一份 LaTeX，共享符号说明。只对具体异常按需读 [图片排错](references/image-troubleshooting.md)。

## 保存与校验

- 使用 [双语模板](assets/paper-note-template.md)。正文逐段或逐条中英对应，数字、表格、引用和公式共享。用实验与结论证据写一段 90–140 词的英文口播，覆盖问题、方法、主要结果及限制。传入 UTF-8 纯文本，运行 python scripts/speak_summary.py SCRIPT.txt OUTPUT.wav。论文口播每篇独立从 Andrew、Ava、Guy、Christopher、Jenny、David、Mark、Zira 八种美式音色等概率抽取。Andrew 和 Ava 是手动首选，用户指定音色时传 --voice NAME。前五种在线合成，只传英文口播稿；后三种在 Windows 本机生成。记录实际音色为 audio_voice，失败时用同一音色重试，保留已有音频或注明尚未生成。首个正文内容嵌入本地 WAV，紧接原样英文稿与中文对照。
- 词汇各选约 5 个高频内容词与生僻术语。高频词标索引计数，术语须在原文出现。每项给 IPA、中英文释义与带页码的论文例句短引，音标无法核实时标待核对。按正文与附录覆盖范围说明词频口径。
- 读取 ../_shared/user-config.json 及可选本地覆盖。按 Zotero 分类保存为 论文笔记/分类/方法名.md，不确定分类放 _待整理。首现核心概念使用内联 wikilink。按 [概念分类规则](references/concept-categories.md) 补缺失概念、添加代表工作。
- 写入前逐项核对图片和音频实际存在、实验数字有出处、英文稿与音频输入一致。保存后运行 ../update-paper-reading-table/scripts/update_paper_reading_table.py --note NOTE.md。目录索引和笔记仓库提交/推送遵循共享配置。提交只暂存本篇关联文件。
- 只读取当前模式用到的资源。索引和裁图在本地执行，按需加载页段和低分辨率预览。保存后在对话里给路径、核心结论与缺失项。完整精读直接写入目标笔记。
