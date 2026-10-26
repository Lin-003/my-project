# BERT 中文 NER 试跑：BERT_BASE_CHINESE_NER_20261014_001

## 结果摘要

| 指标 | 结果 |
|---|---:|
| Validation Micro Precision | 0.8868 |
| Validation Micro Recall | 0.9162 |
| Validation Micro F1 | 0.9012 |
| 训练轮数 | 3 |
| 每轮训练耗时 | 38.748 / 38.444 / 38.481 秒 |
| 每轮验证耗时 | 1.117 / 1.085 / 1.075 秒 |
| 训练与验证循环总耗时 | 119.842 秒，不含模型加载和分词/tokenization |
| 最佳轮验证吞吐量 | 585.87 条/秒（630 条 / 1.0753 秒） |
| 峰值 CUDA allocated | 2,450,502,144 bytes（约 2.28 GiB） |
| 峰值 CPU 内存 / 完整命令墙钟 | 未采集 |
| 重复次数 | 1；探索性试跑 |

## 实验设置

- 模型：ModelScope `AI-ModelScope/bert-base-chinese`，以 `BertForMaskedLM` 预训练权重初始化编码器；新建 token-classification 分类头后微调。
- 数据：4,997 条训练、630 条验证，使用固定的按药材分组 80/10/10 切分，seed `20261014`。来源是自动标注银标数据；验证集未经人工复核，不能作为最终金标准。
- 训练：AdamW，学习率 `3e-5`，batch size 16，3 epochs，FP16 autocast，最大 150 个非空白字符。
- BIO 对齐：tokenizer 会跳过空格和换行，因此字符及对应标签在 tokenization 前同步排除空白；冒烟检查已验证字符/标签对齐。
- 硬件与环境：Windows 11；Python 3.12.6；PyTorch `2.6.0+cu124`；Transformers `4.57.1`；CUDA 12.4；NVIDIA GeForce RTX 4060 Laptop GPU（8 GiB）。隔离环境位于 `%LOCALAPPDATA%/bencao-experiments/cuda-venv`，未更改项目原 CPU 环境。

## 实体类型指标

| 类型 | Precision | Recall | F1 | Gold 数 |
|---|---:|---:|---:|---:|
| ALIAS | 0.9535 | 0.9762 | 0.9647 | 42 |
| BOOK | 0.9880 | 0.9946 | 0.9913 | 746 |
| FORMULA | 0.9422 | 0.9021 | 0.9217 | 235 |
| HARVEST | 0.9231 | 0.9677 | 0.9449 | 62 |
| HERB | 0.5751 | 0.5875 | 0.5813 | 417 |
| INDICATION | 0.9728 | 0.9885 | 0.9806 | 434 |
| MERIDIAN | 0.7059 | 0.8889 | 0.7869 | 27 |
| ORIGIN | 0.7778 | 0.9545 | 0.8571 | 66 |
| PART | 0.7011 | 0.7349 | 0.7176 | 83 |
| PERSON | 0.9922 | 1.0000 | 0.9961 | 636 |
| PROCESSING | 0.6527 | 0.8934 | 0.7543 | 122 |
| PROPERTY | 0.9263 | 1.0000 | 0.9617 | 88 |

## 费用

- API：0 CNY；未调用外部推理 API。
- 云端计算：0 CNY；训练和推理均在本机 GPU。
- 已知可计费费用：0 CNY。
- 电费、能耗、总成本：未测量，记为 `N/A`；未计入设备折旧。
- 预训练权重下载：411,577,189 bytes；未产生单独 API 费用。

## 可追溯性

- 基础权重 SHA-256：`8A693DB616EAF647ED2BFE531E1FA446637358FC108A8BF04E8D4DB17E837EE9`
- 最佳微调权重 SHA-256：`C92CC71AC97FABB400D20EB7D4180DC94B246962B3EDE2DBC195B8DAFCB37DDA`
- 训练集 SHA-256：`983C4D2B65F0CC6CA4AFBCD51C2F0E4910195F6664AD121262D1E9ECDA6AA604`
- 验证集 SHA-256：`486C05E16EBF0F3DE2AB9D254DD0C3047F426F135B51BE0B64FB262C76ED8F18`
- 配置快照：`论文研究/experiment/configs/BERT_BASE_CHINESE_NER_20261014_001.json`
- 原始逐轮输出：`论文研究/logs/BERT_BASE_CHINESE_NER_20261014_001.log`
- 微调权重保存在用户缓存而非仓库：`%LOCALAPPDATA%/bencao-experiments/runs/BERT_BASE_CHINESE_NER_20261014_001/best_model/`

这是银标验证集上的单次探索性结果。它与此前 BiLSTM 的随机 85/15 验证划分并不相同，不能直接据此宣称 BERT 优于 BiLSTM；最终比较应在人工复核后的冻结测试集上进行，并进行重复试验。

## 本机候选模型状态

- BiLSTM-CRF：已在 CPU 上完成基线试跑，结果见 `NER_BiLSTM_20261014_001.md`。
- 中文 BERT：本次已在 RTX 4060 上完成三轮 NER 微调。
- `deepseek-r1:1.5b`：Ollama 显示模型 family 为 `qwen2`，按要求排除，未运行。
- InternLM2 1.8B：本地无缓存；拉取 1.1 GB 权重时速度约 40 KB/s（到 56%），预估剩余超过 3 小时后中止，未运行。
- RoBERTa / ERNIE：目前探测的 ModelScope 镜像地址返回 404，未下载、未运行。
