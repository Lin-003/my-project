import pandas as pd
import matplotlib.pyplot as plt
import matplotlib
import shutil
import os
import numpy as np
from collections import Counter
import re
import warnings
warnings.filterwarnings('ignore')

# ── 全局字体设置 ──
# 设置中文字体，确保中文能正常显示
matplotlib.rcParams['font.sans-serif'] = ['SimHei', 'Microsoft YaHei', 'KaiTi', 'FangSong']
matplotlib.rcParams['font.family'] = 'sans-serif'
matplotlib.rcParams['axes.unicode_minus'] = False
# 使用 'normal' 而非 'bold' 避免 SimHei 不支持 bold 字重的警告
matplotlib.rcParams['font.weight'] = 'normal'

# ── 读取数据 ──
# 读取上级目录中的Excel文件
excel_path = '../规范化医案收集表头示例.xlsx'
if not os.path.exists(excel_path):
    excel_path = '规范化医案收集表头示例.xlsx'
df = pd.read_excel(excel_path)
print(f"共 {len(df)} 条医案")

# ═══════════════════════════════════════════
# 工具函数
# ═══════════════════════════════════════════
def split_semicolon(s):
    """按中文/英文分号拆分，返回非空列表"""
    if pd.isna(s) or str(s).strip() == '未提及' or str(s).strip() == '':
        return []
    # 统一替换英文分号为中文分号再拆分
    s = str(s).replace(';', '；').replace('；；', '；')
    parts = [p.strip() for p in s.split('；') if p.strip()]
    return parts

def extract_keywords(text, keywords):
    """从文本中提取命中的关键词"""
    found = set()
    text = str(text)
    for kw in keywords:
        if kw in text:
            found.add(kw)
    return found

def plot_bar(ax, labels, values, title, xlabel='', ylabel='频次', color='#4C72B0',
             horizontal=False, top_n=None, fontsize_labels=10, fontsize_title=13):
    """通用柱状图绘制"""
    if top_n:
        idx = np.argsort(values)[-top_n:][::-1]
        labels, values = [labels[i] for i in idx], [values[i] for i in idx]
    if horizontal:
        bars = ax.barh(range(len(labels)), values, color=color, edgecolor='white', height=0.7)
        ax.set_yticks(range(len(labels)))
        ax.set_yticklabels(labels, fontsize=fontsize_labels)
        ax.invert_yaxis()
        for bar, v in zip(bars, values):
            ax.text(bar.get_width() + max(values) * 0.01, bar.get_y() + bar.get_height() / 2,
                    str(v), va='center', fontsize=9)
        ax.set_xlabel(ylabel, fontsize=11)
    else:
        bars = ax.bar(range(len(labels)), values, color=color, edgecolor='white', width=0.7)
        ax.set_xticks(range(len(labels)))
        ax.set_xticklabels(labels, rotation=30, ha='right', fontsize=fontsize_labels)
        for bar, v in zip(bars, values):
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(values) * 0.02,
                    str(v), ha='center', fontsize=9)
        ax.set_ylabel(ylabel, fontsize=11)
    ax.set_title(title, fontsize=fontsize_title, pad=12)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='y' if not horizontal else 'x', alpha=0.3, linestyle='--')
    return ax

# ═══════════════════════════════════════════
# 1. 患者基本信息统计
# ═══════════════════════════════════════════
print("\n" + "="*60)
print("模块1：患者基本信息统计")
print("="*60)

fig1, axes1 = plt.subplots(1, 3, figsize=(18, 6))
fig1.suptitle('患者基本信息统计', fontsize=16, y=1.02)

# 1a. 性别分布
gender_df = df['性别'].replace('未提及', np.nan).dropna()
gender_counts = gender_df.value_counts()
ax = axes1[0]
colors_gender = ['#E74C3C', '#3498DB', '#2ECC71']
wedges, texts, autotexts = ax.pie(gender_counts.values, labels=gender_counts.index,
                                     autopct='%1.1f%%', colors=colors_gender[:len(gender_counts)],
                                     startangle=90, textprops={'fontsize': 12})
for t in autotexts:
    t.set_fontsize(11)
    t# .set_fontweight('bold')
ax.set_title(f'性别分布 (n={len(gender_counts)})', fontsize=13)

# 1b. 年龄分布（提取数值）
def extract_age(s):
    if pd.isna(s) or str(s).strip() == '未提及':
        return None
    m = re.search(r'(\d+)', str(s))
    return int(m.group(1)) if m else None

df['年龄数值'] = df['年龄'].apply(extract_age)
age_df = df['年龄数值'].dropna()
ax = axes1[1]
if len(age_df) > 0:
    bins = [0, 18, 30, 45, 60, 75, 100]
    labels_age = ['0-18', '19-30', '31-45', '46-60', '61-75', '75+']
    age_cut = pd.cut(age_df, bins=bins, labels=labels_age, right=True)
    age_counts = age_cut.value_counts().sort_index()
    bars = ax.bar(range(len(age_counts)), age_counts.values,
                  color='#E67E22', edgecolor='white', width=0.7)
    ax.set_xticks(range(len(age_counts)))
    ax.set_xticklabels(age_counts.index, fontsize=10)
    for bar, v in zip(bars, age_counts.values):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3,
                str(v), ha='center', fontsize=10)
    ax.set_ylabel('人数', fontsize=11)
    ax.set_title(f'年龄分布 (n={len(age_df)})', fontsize=13)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='y', alpha=0.3, linestyle='--')
else:
    ax.text(0.5, 0.5, '无有效年龄数据', ha='center', va='center', fontsize=12)
    ax.set_title('年龄分布', fontsize=13)

# 1c. 诊次分布
visit_counts = df['诊次'].value_counts().head(8)
ax = axes1[2]
bars = ax.bar(range(len(visit_counts)), visit_counts.values,
              color='#9B59B6', edgecolor='white', width=0.7)
ax.set_xticks(range(len(visit_counts)))
ax.set_xticklabels(visit_counts.index, rotation=30, ha='right', fontsize=9)
for bar, v in zip(bars, visit_counts.values):
    ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.3,
            str(v), ha='center', fontsize=10)
ax.set_ylabel('医案数', fontsize=11)
ax.set_title(f'诊次分布 (Top 8)', fontsize=13)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.grid(axis='y', alpha=0.3, linestyle='--')

fig1.tight_layout()
fig1.savefig('患者基本信息统计.png', dpi=150, bbox_inches='tight')
plt.close(fig1)
print("[OK] 保存: 01_患者基本信息统计.png")

# ═══════════════════════════════════════════
# 2. 症状频次统计 & 症状共现统计
# ═══════════════════════════════════════════
print("\n" + "="*60)
print("模块2：症状频次统计 & 症状共现统计")
print("="*60)

# 2a. 症状频次
all_symptoms = []
for s in df['规范症状']:
    parts = split_semicolon(s)
    all_symptoms.extend(parts)

sym_counter = Counter(all_symptoms)
print(f"共提取到 {len(all_symptoms)} 条症状记录，去重后 {len(sym_counter)} 种症状")
print("Top 10 症状:")
for sym, cnt in sym_counter.most_common(10):
    print(f"  {sym}: {cnt}")

fig2, axes2 = plt.subplots(1, 2, figsize=(18, 7))
fig2.suptitle('症状频次统计', fontsize=16, y=1.02)

# 横向柱状图 - Top 15
top_n = 15
top_syms = sym_counter.most_common(top_n)
labels = [s for s, _ in reversed(top_syms)]
values = [c for _, c in reversed(top_syms)]
ax = axes2[0]
cmap = matplotlib.colormaps['Blues']
norm_vals = np.array(values) / max(values)
colors = [cmap(0.3 + 0.6 * v) for v in norm_vals]
bars = ax.barh(range(len(labels)), values, color=colors, edgecolor='white', height=0.7)
ax.set_yticks(range(len(labels)))
ax.set_yticklabels(labels, fontsize=11)
for bar, v in zip(bars, values):
    ax.text(bar.get_width() + 0.5, bar.get_y() + bar.get_height() / 2,
            str(v), va='center', fontsize=10)
ax.set_xlabel('出现频次', fontsize=11)
ax.set_title(f'症状频次 Top {top_n}', fontsize=13)
ax.spines['top'].set_visible(False)
ax.spines['right'].set_visible(False)
ax.grid(axis='x', alpha=0.3, linestyle='--')

# 饼图 - Top 5 + 其他
ax = axes2[1]
top5 = sym_counter.most_common(5)
top5_labels = [s for s, c in top5]
top5_vals = [c for _, c in top5]
other_val = sum(c for _, c in sym_counter.most_common()) - sum(top5_vals)
pie_labels = top5_labels + ['其他']
pie_vals = top5_vals + [other_val]
pie_colors = ['#E74C3C', '#3498DB', '#2ECC71', '#F39C12', '#9B59B6', '#BDC3C7']
wedges, texts, autotexts = ax.pie(pie_vals, labels=pie_labels, autopct='%1.1f%%',
                                    colors=pie_colors, startangle=90,
                                    textprops={'fontsize': 11})
for t in autotexts:
    t.set_fontsize(9)
    t# .set_fontweight('bold')
ax.set_title('症状构成比例 (Top 5 + 其他)', fontsize=13)

fig2.tight_layout()
fig2.savefig('症状频次统计.png', dpi=150, bbox_inches='tight')
plt.close(fig2)
print("[OK] 保存: 02_症状频次统计.png")

# 2b. 症状共现矩阵 (Top 症状)
print("\n--- 症状共现矩阵 ---")
top_cooccur = 10
top_sym_names = [s for s, _ in sym_counter.most_common(top_cooccur)]
# 构建共现矩阵
cooccur_matrix = np.zeros((top_cooccur, top_cooccur), dtype=int)
for s in df['规范症状']:
    parts = set(split_semicolon(s))
    indices = [i for i, name in enumerate(top_sym_names) if name in parts]
    for i in indices:
        for j in indices:
            if i != j:
                cooccur_matrix[i][j] += 1

fig3, ax3 = plt.subplots(figsize=(11, 9))
im = ax3.imshow(cooccur_matrix, cmap='YlOrRd', aspect='auto')
ax3.set_xticks(range(top_cooccur))
ax3.set_yticks(range(top_cooccur))
ax3.set_xticklabels(top_sym_names, rotation=45, ha='right', fontsize=10)
ax3.set_yticklabels(top_sym_names, fontsize=10)
for i in range(top_cooccur):
    for j in range(top_cooccur):
        val = cooccur_matrix[i][j]
        if val > 0:
            color = 'white' if val > cooccur_matrix.max() * 0.6 else 'black'
            ax3.text(j, i, str(val), ha='center', va='center', fontsize=9, color=color)
ax3.set_title(f'症状共现矩阵 (Top {top_cooccur} 症状)', fontsize=14, pad=15)
plt.colorbar(im, ax=ax3, shrink=0.8, label='共现次数')
fig3.tight_layout()
fig3.savefig('症状共现矩阵.png', dpi=150, bbox_inches='tight')
plt.close(fig3)
print("[OK] 保存: 03_症状共现矩阵.png")

# 同时输出共现对 Top 10
print("\n症状共现对 Top 10:")
pairs = []
for i in range(top_cooccur):
    for j in range(i + 1, top_cooccur):
        if cooccur_matrix[i][j] > 0:
            pairs.append((top_sym_names[i], top_sym_names[j], cooccur_matrix[i][j]))
pairs.sort(key=lambda x: -x[2])
for a, b, c in pairs[:10]:
    print(f"  {a} <-> {b}: 共现 {c} 次")

# ═══════════════════════════════════════════
# 3. 舌象 & 脉象频次统计
# ═══════════════════════════════════════════
print("\n" + "="*60)
print("模块3：舌象、脉象频次统计")
print("="*60)

fig4, axes4 = plt.subplots(2, 2, figsize=(18, 14))
fig4.suptitle('舌象与脉象频次统计', fontsize=16, y=1.01)

# ── 舌象关键词提取 ──
tongue_keywords = [
    '舌红', '舌淡', '舌苔白', '舌苔黄', '舌苔腻', '舌苔厚',
    '舌绛', '舌燥', '舌润', '舌胖', '舌瘦', '舌裂',
    '苔少', '苔黄腻', '苔白腻', '舌尖红', '舌边红', '舌暗'
]
def extract_tongue(text):
    return extract_keywords(text, tongue_keywords)

all_tongue = Counter()
for t in df['舌象'].dropna():
    found = extract_tongue(t)
    for kw in found:
        all_tongue[kw] += 1

print("舌象关键词频次:")
for kw, cnt in all_tongue.most_common():
    print(f"  {kw}: {cnt}")

# 3a. 舌象横向柱状图
ax = axes4[0][0]
if len(all_tongue) > 0:
    top_tongue = all_tongue.most_common(10)
    labels_t = [s for s, _ in reversed(top_tongue)]
    values_t = [c for _, c in reversed(top_tongue)]
    cmap = matplotlib.colormaps['Reds']
    norm_t = np.array(values_t) / max(values_t)
    colors_t = [cmap(0.3 + 0.6 * v) for v in norm_t]
    bars = ax.barh(range(len(labels_t)), values_t, color=colors_t, edgecolor='white', height=0.7)
    ax.set_yticks(range(len(labels_t)))
    ax.set_yticklabels(labels_t, fontsize=11)
    for bar, v in zip(bars, values_t):
        ax.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
                str(v), va='center', fontsize=10)
    ax.set_xlabel('出现频次', fontsize=11)
    ax.set_title('舌象特征频次 Top 10', fontsize=13)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='x', alpha=0.3, linestyle='--')
else:
    ax.text(0.5, 0.5, '无有效舌象数据', ha='center', va='center', fontsize=12)

# ── 脉象关键词提取 ──
pulse_keywords = [
    '弦', '细', '数', '沉', '滑', '缓', '弱', '涩',
    '洪', '浮', '迟', '结', '促', '虚', '实', '紧',
    '濡', '微', '硬'
]
def extract_pulse(text):
    found = set()
    text = str(text)
    for kw in pulse_keywords:
        # 避免误匹配（如"弦"匹配"弦细"中的"弦"）
        if kw in text:
            found.add(kw)
    return found

all_pulse = Counter()
for p in df['脉象'].dropna():
    found = extract_pulse(p)
    for kw in found:
        all_pulse[kw] += 1

print("\n脉象关键词频次:")
for kw, cnt in all_pulse.most_common():
    print(f"  {kw}: {cnt}")

# 3b. 脉象横向柱状图
ax = axes4[0][1]
if len(all_pulse) > 0:
    top_pulse = all_pulse.most_common(12)
    labels_p = [s for s, _ in reversed(top_pulse)]
    values_p = [c for _, c in reversed(top_pulse)]
    cmap3 = matplotlib.colormaps['Greens']
    norm_p = np.array(values_p) / max(values_p)
    colors_p = [cmap3(0.3 + 0.6 * v) for v in norm_p]
    bars = ax.barh(range(len(labels_p)), values_p, color=colors_p, edgecolor='white', height=0.7)
    ax.set_yticks(range(len(labels_p)))
    ax.set_yticklabels(labels_p, fontsize=11)
    for bar, v in zip(bars, values_p):
        ax.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
                str(v), va='center', fontsize=10)
    ax.set_xlabel('出现频次', fontsize=11)
    ax.set_title('脉象特征频次 Top 12', fontsize=13)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='x', alpha=0.3, linestyle='--')
else:
    ax.text(0.5, 0.5, '无有效脉象数据', ha='center', va='center', fontsize=12)

# 3c. 舌象饼图
ax = axes4[1][0]
if len(all_tongue) >= 5:
    top5t = all_tongue.most_common(5)
    labels5t = [s for s, c in top5t]
    vals5t = [c for _, c in top5t]
    other_t = sum(c for _, c in all_tongue.items()) - sum(vals5t)
    pie_labels_t = labels5t + ['其他']
    pie_vals_t = vals5t + [other_t]
    pie_colors_t = ['#E74C3C', '#3498DB', '#2ECC71', '#F39C12', '#9B59B6', '#BDC3C7']
    wedges, texts, autotexts = ax.pie(pie_vals_t, labels=pie_labels_t, autopct='%1.1f%%',
                                        colors=pie_colors_t[:len(pie_labels_t)], startangle=90,
                                        textprops={'fontsize': 11})
    for t in autotexts:
        t.set_fontsize(9)
        t# .set_fontweight('bold')
    ax.set_title('舌象特征构成 (Top 5 + 其他)', fontsize=13)
else:
    ax.text(0.5, 0.5, '数据不足', ha='center', va='center', fontsize=12)

# 3d. 脉象饼图
ax = axes4[1][1]
if len(all_pulse) >= 5:
    top5p = all_pulse.most_common(5)
    labels5p = [s for s, c in top5p]
    vals5p = [c for _, c in top5p]
    other_p = sum(c for _, c in all_pulse.items()) - sum(vals5p)
    pie_labels_p = labels5p + ['其他']
    pie_vals_p = vals5p + [other_p]
    pie_colors_p = ['#1ABC9C', '#E67E22', '#34495E', '#D35400', '#8E44AD', '#BDC3C7']
    wedges, texts, autotexts = ax.pie(pie_vals_p, labels=pie_labels_p, autopct='%1.1f%%',
                                        colors=pie_colors_p[:len(pie_labels_p)], startangle=90,
                                        textprops={'fontsize': 11})
    for t in autotexts:
        t.set_fontsize(9)
        t# .set_fontweight('bold')
    ax.set_title('脉象特征构成 (Top 5 + 其他)', fontsize=13)
else:
    ax.text(0.5, 0.5, '数据不足', ha='center', va='center', fontsize=12)

fig4.tight_layout()
fig4.savefig('舌象脉象频次统计.png', dpi=150, bbox_inches='tight')
plt.close(fig4)
print("[OK] 保存: 04_舌象脉象频次统计.png")

# ═══════════════════════════════════════════
# 4. 证型频次统计
# ═══════════════════════════════════════════
print("\n" + "="*60)
print("模块4：证型频次统计")
print("="*60)

# 从病机/证型列中提取核心证型关键词
zheng_type_keywords = [
    '阴虚', '阳虚', '气虚', '血虚', '气血不足',
    '肝火', '肝阳上亢', '肝血', '肝郁',
    '痰湿', '痰热', '痰火',
    '心肾不交', '脾胃虚寒', '脾肾虚',
    '不寐', '失眠',
    '中寒痰饮', '湿热', '湿温',
    '瘀血', '血瘀', '血热',
    '虚阳上浮', '阴阳两虚'
]
def extract_zheng(text):
    return extract_keywords(text, zheng_type_keywords)

all_zheng = Counter()
for col in ['证型', '病机']:
    for v in df[col].dropna():
        found = extract_zheng(v)
        for kw in found:
            all_zheng[kw] += 1

# 也统计中医病名
all_disease = df['中医病名'].dropna()
disease_counter = Counter()
for d in all_disease:
    disease_counter[str(d).strip()] += 1

print("证型/病机关键词频次:")
for kw, cnt in all_zheng.most_common(15):
    print(f"  {kw}: {cnt}")

print("\n中医病名频次:")
for kw, cnt in disease_counter.most_common():
    print(f"  {kw}: {cnt}")

fig5, axes5 = plt.subplots(1, 2, figsize=(18, 7))
fig5.suptitle('证型与中医病名频次统计', fontsize=16, y=1.02)

# 4a. 证型关键词横向柱状图
ax = axes5[0]
if len(all_zheng) > 0:
    top_z = all_zheng.most_common(12)
    labels_z = [s for s, _ in reversed(top_z)]
    values_z = [c for _, c in reversed(top_z)]
    cmap_z = matplotlib.colormaps['Purples']
    norm_z = np.array(values_z) / max(values_z)
    colors_z = [cmap_z(0.3 + 0.6 * v) for v in norm_z]
    bars = ax.barh(range(len(labels_z)), values_z, color=colors_z, edgecolor='white', height=0.7)
    ax.set_yticks(range(len(labels_z)))
    ax.set_yticklabels(labels_z, fontsize=11)
    for bar, v in zip(bars, values_z):
        ax.text(bar.get_width() + 0.3, bar.get_y() + bar.get_height() / 2,
                str(v), va='center', fontsize=10)
    ax.set_xlabel('出现频次', fontsize=11)
    ax.set_title('证型/病机关键词频次 Top 12', fontsize=13)
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.grid(axis='x', alpha=0.3, linestyle='--')
else:
    ax.text(0.5, 0.5, '无有效证型数据', ha='center', va='center', fontsize=12)

# 4b. 中医病名饼图
ax = axes5[1]
if len(disease_counter) > 0:
    # 不寐占比极大，做饼图
    labels_d = list(disease_counter.keys())
    vals_d = list(disease_counter.values())
    colors_d = plt.cm.Set3(np.linspace(0, 1, len(labels_d)))
    wedges, texts, autotexts = ax.pie(vals_d, labels=labels_d, autopct='%1.1f%%',
                                        colors=colors_d, startangle=90,
                                        textprops={'fontsize': 10})
    for t in autotexts:
        t.set_fontsize(8)
        t# .set_fontweight('bold')
    ax.set_title('中医病名构成', fontsize=13)
else:
    ax.text(0.5, 0.5, '无有效病名数据', ha='center', va='center', fontsize=12)

fig5.tight_layout()
fig5.savefig('证型频次统计.png', dpi=150, bbox_inches='tight')
plt.close(fig5)
print("[OK] 保存: 05_证型频次统计.png")

# ═══════════════════════════════════════════
# 汇总输出
# ═══════════════════════════════════════════
print("\n" + "="*60)
print("所有图表已生成完毕")
print("="*60)
print("""
生成的文件：
  1. 01_患者基本信息统计.png  — 性别/年龄/诊次分布
  2. 02_症状频次统计.png     — 症状频次柱状图 + 饼图
  3. 03_症状共现矩阵.png     — Top 10 症状共现热力图
  4. 04_舌象脉象频次统计.png — 舌象/脉象特征频次 + 构成比
  5. 05_证型频次统计.png     — 证型关键词 + 中医病名构成
""")
