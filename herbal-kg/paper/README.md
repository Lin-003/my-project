# 本草纲目多模型评测论文工作区

本目录用于新论文的实验设计、结果归档和稿件撰写。主项目仍是数据、训练脚本和模型权重的唯一来源；此处只保存论文专属材料和必要的研究记录，避免复制后版本分叉。

## 目录结构

- `manuscript/`：论文提纲、正文与投稿材料。
- `experiment/configs/`：每个实验的参数快照。
- `experiment/scripts/`：论文专用的新增实验脚本。主项目已有脚本先通过相对路径复用，不在这里复制维护。
- `experiment/scripts/run_ner_transformer.py`：使用本地 Transformers 权重，在固定按药材分组的 BIO 划分上微调并记录验证指标、耗时和 CUDA 峰值显存。
- `experiment/benchmark实验表格模板.csv`：模型评测结果表模板。
- `results/benchmark_results.csv`：实际运行结果账本；每行通过实验 ID 对应配置、日志和报告。
- `results/`：汇总结果、图表及其生成说明；不要覆盖原始实验日志。
- `logs/`：运行日志、计时记录和错误记录。
- `metadata/`：数据版本、校验值、实验环境等元信息。

## 内容归属

论文提纲和 benchmark 模板仅在本目录维护。项目级研究推进方案、背景报告、初稿和专利技术方案保留在项目根目录，避免在此处维护重复副本。

## 复用主项目资源

从项目根目录运行命令，确保脚本的相对路径解析与现有实现一致：

```powershell
.\.venv\Scripts\python eval_ner.py --split
```

当前相关资源位于项目根目录：

- `eval_ner.py`：NER 评估脚本。
- `train_ner_full.py`：NER 模型、数据集和指标实现。
- `corrected_bio.json`、`labeled_bio.json`：BIO 标注数据候选；实际使用文件需在实验记录中写明。
- `ner_model/ner_model.pt`：现有 NER 模型检查点。
- `本草纲目.json`、`kg_conflicts.json` 等：结构化药材与冲突数据。
- `TCM_LLM-main/TCM_LLM-main/`：LLM 微调参考项目。

不要把上述数据集、模型权重或 `.venv/` 复制到本目录。若论文需要冻结数据版本，在 `metadata/` 记录文件路径、大小、修改时间和 SHA-256；若需长期独立归档，应明确数据授权、存储位置及版本号。

## 实验记录约定

每次实验应有唯一 ID，并在 `experiment/configs/` 保存配置快照，在 `logs/` 保存运行日志，在 `results/` 保存机器可读结果。至少记录：

- 模型名称、权重/服务版本及来源
- 任务、数据文件、数据哈希、数据划分及随机种子
- 提示词、解码参数、检索参数（适用时）
- Python、框架、依赖版本，操作系统和硬件
- 训练耗时、推理耗时、吞吐量、峰值显存及费用来源
- P、R、F1 的计算粒度、样本数、重复次数和均值/标准差

费用分项记录 API、云端计算和本地电费；未测量的费用填 `N/A`，同时单列已知可计费费用，不能将未测得的总成本记为零。

不得把尚未实测的数据填成实验结论。外部 API 的费用、模型版本和限流条件也应记录日期与来源。

## 推荐推进顺序

1. 固定论文任务定义和测试集，避免同一测试样本参与调参。
2. 先复现现有 NER 基线，并检查数据划分与训练脚本一致。
3. 每次只增加一个模型或增强因素，保留原始结果。
4. 完成结果核验后再绘制图表、撰写结果分析。
5. RAG 方案与专利构思可并行验证，但论文结论必须以实际实验为依据。

## 本机模型试跑状态

- 已完成：BiLSTM-CRF 本地 CPU 基线；中文 BERT、MacBERT、ELECTRA-base、ELECTRA-small 各三次 CUDA 银标 NER 微调。逐次数据见 `results/encoder_NER_repeats_20261015.csv`，汇总见 `results/中文编码器_NER_三次重复汇总_20261015.md`。
- 未运行：本机缓存的 `deepseek-r1:1.5b` 属于 `qwen2` 家族，按实验约束跳过；InternLM2 1.8B 下载速度约 40 KB/s，下载到 56% 后中止；目前没有找到可用的 RoBERTa/ERNIE 镜像。
- BERT/MacBERT 的 CUDA 环境、运行摘要和微调权重保存在 `%LOCALAPPDATA%/bencao-experiments/`，不写入版本库；配置快照记录权重及数据 SHA-256。本机 RTX 4060 已由 CUDA PyTorch 实际调用，无需手动开启额外加速开关。
