# 加州房价端到端回归预测（Pipeline + 调参 + 不确定度评估）

用加州各区普查数据预测房屋价格中位数，重点不在「跑出一个模型」，而在三件事：
**切分可信、预处理不泄漏、指标带不确定度**。

![模型对比](images/04_model_rmse_comparison.png)

> 图由 notebook 输出整理：横向前三项为各模型的 10 折交叉验证 RMSE 对比，末项为最终模型在**测试集**上的 RMSE。

## 数据

`data/housing.csv`：约 20,000 行 × 10 列（1990 年加州普查）。目标变量 `median_house_value` 呈长尾，
且与 `median_income` 高度相关 —— 这两点决定了后面所有评估设计。

| 图 | 内容 |
|---|---|
| `images/01_housing_price_map.png` | 房价地理分布（经纬度散点，颜色=价格，大小=人口） |
| `images/02_income_category_distribution.png` | 收入分层后的各层占比 |
| `images/03_income_vs_price.png` | 收入与房价的相关性 |

## 流程

```
取数 → EDA（分布 / 相关性 / 地理可视化）
     → 按收入分层抽样切分训练-测试集（StratifiedShuffleSplit）
     → 衍生特征：rooms_per_household / bedrooms_per_room / population_per_household
                   + 经纬度 KMeans 聚类相似度特征
     → Pipeline + ColumnTransformer（数值：中位数填充 + 标准化；类别：One-Hot）
     → 模型对比：LinearRegression / DecisionTree / RandomForest（10 折 CV RMSE）
     → GridSearchCV → RandomizedSearchCV
     → 测试集评估 + bootstrap 95% 置信区间
```

## 关键结果

| 阶段 | 指标 |
|---|---|
| 线性回归基线（10 折 CV） | RMSE ≈ **68,973** |
| 网格搜索阶段最优 `mean_test_rmse` | ≈ **43,590** |
| 最终模型（随机森林 + 完整 Pipeline）测试集 | RMSE = **41,445.5** |
| 测试集 RMSE 95% 置信区间（SciPy bootstrap） | **(39,521, 43,702)** |

三个设计选择及其理由：

- **分层抽样**：目标与收入强相关，纯随机切分会让训练/测试集的收入分布漂移，评估结果不稳定。
- **Pipeline 封装全部预处理**：填充与标准化的统计量只能在训练折上学到，否则测试信息泄漏进模型；
  同时整条流水线可以作为一个 estimator 交给 `GridSearchCV`，预处理参数也能一起搜索。
- **bootstrap 置信区间**：单点 RMSE 无法回答「换个测试集会不会差很多」，重采样给区间才能判断两个模型是否真的不同。

## 复现

```bash
pip install -r requirements.txt
jupyter lab notebooks/02_end_to_end_machine_learning_project.ipynb
```

`data/housing.csv` 已随仓库提供，notebook 中的输出（含全部图与指标）保留未清理。

## 诚实边界

- 本项目主流程跟随《Hands-On Machine Learning with Scikit-Learn, Keras & PyTorch》第 2 章的端到端案例，
  属于**系统复现**；模型对比、超参搜索区间、比值特征与聚类相似度特征、bootstrap 置信区间是本人在复现基础上追加的实验。
- 未声称提出新算法，也未在生产环境上线。
- 数据是 1990 年静态快照，任何「预测当下房价」的表述都不成立。
- 未做特征漂移监控与线上服务化，这两块属于工程范畴，不在本仓库范围内。
