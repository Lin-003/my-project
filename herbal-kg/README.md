# 《本草纲目》知识图谱构建与应用研究

把 185 万字、纯文本的古籍刻本，做成一个能查询、能追问来源、能自评质量的图数据库；
并且用**同一份数据划分**对比 4 种中文编码器的 NER 表现，把「准确率」这个说法落到可复算的数字上。

![概览](images/kg_overview.svg)

> 概览图由 `figures/build_overview_svg.py` 生成（纯标准库输出 SVG，可直接重新运行），图中每个数字都能在
> `docs/reports/数据与知识图谱质量验收报告.md` 与 `paper/experiment/results/` 里逐项核对。

---

## 1. 要解决的问题

古籍本草文本是自由文本：一味药的性质、归经、主治、附方、产地、采收、炮制混在连续的句子里，
人读得懂，机器读不懂。这个项目依次回答四个问题：

1. **能不能切？** 把「卷—部—条目」的层级结构从纯文本里解析出来。
2. **能不能抽？** 在只有几百味药的人工标注预算下，怎么把实体标注摊到 1,601 味药上。
3. **抽出来对不对？** 用可复现的评测口径，而不是「看起来还行」。
4. **抽出来矛盾怎么办？** 同一味药的性味在不同版本/条目里冲突时，怎么分层结案而不是随手取一个。

## 2. 结果速览

| 环节 | 产出 | 关键数字 |
|---|---|---|
| 语料解析 | 正则 + 状态机按「卷—部—条目」切分 | 185 万字 / 37,398 行 → 1,601 味药材、7,396 个结构化栏目 |
| 标注生产 | 远监督自动生成 + Label Studio 人工校正 | 6,222 → 6,325 条 BIO；字符—标签对齐严重错误 0 |
| 数据划分 | 按药材分组冻结，避免同一味药跨训练/验证 | 80/10/10 = 4,997 / 630 / 698，split seed 20261014 |
| 图谱构建 | Neo4j / Cypher | 13 类实体 **8,366 节点**、12 类关系 **22,133 关系** |
| 冲突治理 | 五级分类 + 置信度驱动检测 | 78 条分层结案（真实冲突 39 / 低风险 26 / 待人工判断 7 / 等价异文 6）；757 条缺失性味补 474 |
| 模型评测 | BiLSTM-CRF 基线 + 4 种编码器 × 3 seed | BiLSTM-CRF Micro-F1 0.6713；BERT-base **0.9013 ± 0.0041** 最优 |

## 3. 流程

```
金陵本全文 (txt)
   │  zhuan.py / 正则 + 状态机
   ▼
本草纲目.json ── 1,601 味药材 / 7,396 个结构化栏目
   │  auto_label.py（远监督） → convert_to_ls.py → Label Studio 人工校正 → ls_to_bio.py
   ▼
corrected_bio.json ── 6,325 条 BIO；check_quality.py 质检（对齐严重错误 0）
   │  prepare_ner_splits.py（按药材分组 80/10/10）
   ▼
run_ner_transformer.py（4 编码器 × 3 seed） / train_ner_full.py（BiLSTM-CRF 基线）
   │  eval_ner.py（字符级实体 P/R/F1）
   ▼
build_kg.py ── 三元组 → kg_gold.cypher → Neo4j（kg_import.log）
   │  detect_conflicts.py / review_conflicts.py / apply_conflict_resolution.py
   ▼
finalized_conflict_resolution.csv（78 条结案） + 图谱属性回填
```

## 4. 实验：4 种中文编码器 × 3 个随机种子

统一设置：3 epochs、batch 16、AdamW、lr 3e-5、最大 150 非空白字符、RTX 4060 Laptop 8 GiB。
验证集是**银标**（远监督 + 人工校正所得），按药材名分组冻结。

| 模型 | Micro-P | Micro-R | **Micro-F1** | 训练+验证循环（秒） | 峰值 allocated（GiB） |
|---|---:|---:|---:|---:|---:|
| BERT-base-Chinese | 0.8860 ± 0.0060 | 0.9173 ± 0.0023 | **0.9013 ± 0.0041** | 118.2 ± 1.5 | 2.282 |
| Chinese MacBERT-base | 0.8814 ± 0.0125 | 0.9194 ± 0.0043 | 0.8999 ± 0.0044 | 117.2 ± 0.3 | 2.282 |
| Chinese ELECTRA-base | 0.8680 ± 0.0127 | 0.9210 ± 0.0051 | 0.8937 ± 0.0066 | 128.2 ± 0.3 | 2.655 |
| Chinese ELECTRA-small | 0.8740 ± 0.0257 | 0.6802 ± 0.0373 | 0.7646 ± 0.0283 | 38.9 ± 2.0 | 0.621 |

结论严格按数据说话：BERT 与 MacBERT 只差 0.0014（0.14 个百分点），**这个差距在 3 个种子下不足以区分**；
ELECTRA-small 训练快约 3.3 倍、显存只要 0.62 GiB，但 F1 低 0.129 且波动更大——这是「算力换精度」的定量依据。

逐次运行记录、总耗时/吞吐/显存口径见 [`paper/experiment/results/`](paper/experiment/results/)，
配置与哈希见 [`paper/experiment/configs/encoder_NER_repeats_20261015.json`](paper/experiment/configs/)，
12 份原始训练日志在 [`paper/logs/`](paper/logs/)。

### 一个自曝的工程缺陷

旧 evaluator 在解析实体时会把**相邻样本的标签串接**再解析，属于静默的评测错误。
修复方式是在 `run_ner_transformer.py` 里为每条样本插入边界，并用修正后的 evaluator
重算已有 6 个检查点（三组 P/R/F1 在 6 位小数内与旧结果一致，说明该缺陷在这批数据上未改变结论，
但这不代表可以不复核）。ELECTRA 的三次训练均使用修正后的 evaluator。

## 5. 目录结构

```
src/                 解析、远监督标注、质检、建图、冲突治理、评测、API 与前端
  build_kg.py        结构化数据 + BIO → 三元组 → Cypher
  check_quality.py   BIO 对齐/转移/覆盖质检
  detect_conflicts.py / review_conflicts.py / apply_conflict_resolution.py
  train_ner_full.py  BiLSTM-CRF 基线
  api.py / user_api.py / stats_dashboard.py
paper/               实验设计与记录（配置、逐次运行结果、日志、论文提纲）
docs/reports/        质量验收报告、冲突报告、方案与说明书
docs/design/         产品与 API 设计文档
data/                本草纲目.json（结构化药材）、kg_gold.cypher（图谱金标准）、冲突结案记录
logs/kg_import.log   Neo4j 导入日志
figures/             概览图生成脚本（输出 images/kg_overview.svg）
```

## 6. 怎么跑

```bash
pip install -r requirements.txt

# 1) 直接把金标准图谱灌进 Neo4j（仓库内自带完整 Cypher，无需其它数据）
cypher-shell -u neo4j -p <password> -f data/kg_gold.cypher

# 2) 图谱构建预览（不连数据库）
#    --struct 指结构化药材数据（已随仓库分发）；--input 指 BIO/预标注文件（未分发，见第 7 节），
#    两者都要存在才会执行，因此这一步需要先跑出标注数据。
python src/build_kg.py --dry-run \
    --struct data/本草纲目.json \
    --input prelabeled_labelstudio.json

# 3) 质检 / 冲突检测（同样依赖标注数据）
python src/check_quality.py
python src/detect_conflicts.py
```

## 7. 数据可用性

- **已包含**：`data/本草纲目.json`（1,601 味药材结构化结果）、`data/kg_gold.cypher`（8,366 节点 / 22,133 关系金标准）、
  冲突结案记录（78 条 + 复核队列）、`paper/experiment/splits/split_manifest.json`（划分清单）。
- **未包含**：`corrected_bio.json` / `labeled_bio.json`（各约 30 MB）、训练/验证银标（约 26 MB）、
  微调检查点与 GPU 环境。这些可由 `auto_label.py → ls_to_bio.py` 从 `data/本草纲目.json` 重新生成，
  但**生成结果会随规则改动而不同**，所以引用数字时请同时引用报告日期。
- 古籍原文为明万历二十四年金陵胡承龙刻本（公版），扫描件（约 1.9 GB）未纳入仓库。

## 8. 已知局限（照抄验收报告，不做美化）

1. **没有人工金标测试集**：上述 F1 全部是银标验证集结果，不能当泛化性能结论。
2. **部分实体类型覆盖极低**：MERIDIAN 1、ALIAS 2、PART 30、PROCESSING 93 条，需先区分「语料本来没有」和「漏标」。
3. **关系缺原文证据**：多数药材—实体关系未附字符起止位置或证据片段，图谱能表达关联但难以回溯出处。
4. **3 个种子不足以谈显著性**：任何「模型 A 优于模型 B」的说法都需要更多重复或人工复核测试集支撑。
5. `check_quality.py` 输出的 100/100 是启发式门槛分，**不是**准确率，本仓库不把它当质量结论。

## 9. 学到的两件事

- **评测器本身也可能是 bug**：模型分数与评测脚本的边界处理耦合，先修评测器再解释分数。
- **冲突不是脏数据**：78 条里有 6 条是等价异文、26 条是低风险差异，直接覆盖会把「古籍版本事实」抹掉；
  分层结案才留下可追溯的判断记录。
