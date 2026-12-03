# PaperReader

Codex 的论文精读技能。支持 PDF、arXiv 和 Zotero，可输出带本地图片和英文语音的中英对照 Obsidian 笔记。

## 安装

1. 安装 Python 与 PDF 依赖。运行 **python -m pip install -r requirements.txt**。
2. 将 **paper-reader** 放入 **~/.codex/skills/**。共享配置和阅读汇总脚本分别位于同级的 **_shared** 和 **update-paper-reading-table**。已有共享文件时保留现有个性化配置，按需合并代码。
3. 在 **_shared/user-config.local.json** 中覆盖 Obsidian 或 Zotero 路径。默认配置见 **_shared/user-config.json**，笔记的 Git 提交和推送默认关闭。
4. 英文 WAV 需要 FFmpeg。论文自动从八种美式音色等概率抽取。Andrew 和 Ava 为手动首选，可运行 **python paper-reader/scripts/speak_summary.py SCRIPT.txt OUTPUT.wav --voice Andrew**。Andrew、Ava、Guy、Christopher、Jenny 使用在线语音，发送的内容为英文口播稿。David、Mark、Zira 使用 Windows 已安装的本地语音。

## 使用

请 Codex 精读一篇 PDF 并保存到 Obsidian 即可。只要聊天摘要时可说“快速看一下”。

PDF 证据索引由 **python paper-reader/scripts/pdf_evidence.py index PAPER.pdf OUTPUT_DIR** 生成。**render** 子命令按物理页码导出整页预览或坐标裁图，具体参数见 **render --help**。图注、数据集规模与硬件配置由精读流程回到原页核对。资产存放在笔记同目录的 **assets/方法名/** 中。
