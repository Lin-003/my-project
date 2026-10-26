# -*- coding: utf-8 -*-
"""生成仓库首页概览图（纯标准库输出 SVG，无第三方依赖，GitHub 可直接渲染）。

所有数字取自仓库内两份可查文件，未做估算：
- docs/reports/数据与知识图谱质量验收报告.md  §3 去重节点 / 关系表
- paper/experiment/results/中文编码器_NER_三次重复汇总_20261015.md  §汇总结果
"""
import os

W, H = 1660, 780
FONT = "Microsoft YaHei, PingFang SC, SimHei, Noto Sans CJK SC, sans-serif"
INK, MUTED, GRID = "#1a202c", "#4a5568", "#cbd5e0"
BLUE, BLUE2, BLUE3, GREY = "#2B6CB0", "#4A90D9", "#7FB0DE", "#A0AEC0"

nodes = [("Herb", 1601), ("Formula", 3978), ("Book", 1203), ("Origin", 476), ("Alias", 353),
         ("Indication", 182), ("Person", 154), ("Property", 145)]
rels = [("MENTIONED_IN", 6715), ("HAS_FORMULA", 5534), ("CITED_BY", 4464), ("BELONGS_TO", 1601),
        ("HAS_PROPERTY", 1022), ("HAS_ALIAS", 829), ("HAS_INDICATION", 686), ("HAS_ORIGIN", 614)]
models = [("BERT-base", 0.9013, 0.0041), ("MacBERT-base", 0.8999, 0.0044),
          ("ELECTRA-base", 0.8937, 0.0066), ("ELECTRA-small", 0.7646, 0.0283)]

p = []
add = p.append
add(f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">')
add(f'<rect width="{W}" height="{H}" fill="#ffffff"/>')
add(f'<text x="40" y="46" font-family="{FONT}" font-size="25" font-weight="700" fill="{INK}">'
    '《本草纲目》知识图谱规模与 NER 评测概览</text>')
add(f'<text x="40" y="74" font-family="{FONT}" font-size="13.5" fill="{MUTED}">'
    '所有数字取自仓库内可查报告与实验记录，可逐项复核：docs/reports/数据与知识图谱质量验收报告.md · paper/experiment/results/</text>')


def hbars(x, y, w, h, data, title, color):
    add(f'<text x="{x}" y="{y - 16}" font-family="{FONT}" font-size="15.5" font-weight="700" fill="{INK}">{title}</text>')
    mx = max(v for _, v in data)
    row = h / len(data)
    for i, (k, v) in enumerate(data):
        cy = y + i * row
        bw = (v / mx) * (w - 120)
        add(f'<text x="{x}" y="{cy + row / 2 + 4}" font-family="{FONT}" font-size="12" fill="{MUTED}">{k}</text>')
        add(f'<rect x="{x + 118}" y="{cy + 6}" width="{bw:.1f}" height="{row - 13}" rx="2" fill="{color}"/>')
        add(f'<text x="{x + 118 + bw + 8:.1f}" y="{cy + row / 2 + 4}" font-family="{FONT}" font-size="11.5" fill="{INK}">{v:,}</text>')
    add(f'<line x1="{x + 118}" y1="{y}" x2="{x + 118}" y2="{y + h}" stroke="{GRID}" stroke-width="1"/>')


hbars(70, 160, 500, 500, nodes, "节点类型分布（去重后合计 8,366）", BLUE)
hbars(660, 160, 500, 500, rels, "关系类型分布（去重后合计 22,133）", BLUE2)

x0, y0, cw, ch = 1265, 160, 330, 500
add(f'<text x="{x0}" y="{y0 - 16}" font-family="{FONT}" font-size="15.5" font-weight="700" fill="{INK}">'
    '中文编码器 NER（3 seed 均值 土 SD）</text>')
lo, hi = 0.70, 0.94
add(f'<line x1="{x0}" y1="{y0 + ch}" x2="{x0 + cw}" y2="{y0 + ch}" stroke="{GRID}" stroke-width="1"/>')
for i in range(5):
    val = lo + (hi - lo) * i / 4
    yy = y0 + ch - (val - lo) / (hi - lo) * ch
    add(f'<line x1="{x0 - 6}" y1="{yy:.1f}" x2="{x0 + cw}" y2="{yy:.1f}" stroke="{GRID}" stroke-width="1" stroke-dasharray="3 4"/>')
    add(f'<text x="{x0 - 10}" y="{yy + 4:.1f}" text-anchor="end" font-family="{FONT}" font-size="11" fill="{MUTED}">{val:.2f}</text>')
slot = cw / len(models)
for i, (name, v, sd) in enumerate(models):
    bx = x0 + i * slot + slot * 0.18
    bw = slot * 0.64
    bh = (v - lo) / (hi - lo) * ch
    by = y0 + ch - bh
    add(f'<rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="2" fill="{[BLUE, BLUE2, BLUE3, GREY][i]}"/>')
    sdpx = sd / (hi - lo) * ch
    cx = bx + bw / 2
    add(f'<line x1="{cx:.1f}" y1="{by - sdpx:.1f}" x2="{cx:.1f}" y2="{by + sdpx:.1f}" stroke="{INK}" stroke-width="1.2"/>')
    add(f'<line x1="{cx - 9:.1f}" y1="{by - sdpx:.1f}" x2="{cx + 9:.1f}" y2="{by - sdpx:.1f}" stroke="{INK}" stroke-width="1.2"/>')
    add(f'<line x1="{cx - 9:.1f}" y1="{by + sdpx:.1f}" x2="{cx + 9:.1f}" y2="{by + sdpx:.1f}" stroke="{INK}" stroke-width="1.2"/>')
    add(f'<text x="{cx:.1f}" y="{by - sdpx - 8:.1f}" text-anchor="middle" font-family="{FONT}" font-size="11.5" font-weight="700" fill="{INK}">{v:.4f}</text>')
    add(f'<text x="{cx:.1f}" y="{y0 + ch + 20}" text-anchor="middle" font-family="{FONT}" font-size="11" fill="{MUTED}">{name}</text>')

add(f'<line x1="40" y1="{H - 62}" x2="{W - 40}" y2="{H - 62}" stroke="{GRID}" stroke-width="1"/>')
add(f'<text x="40" y="{H - 36}" font-family="{FONT}" font-size="12.5" fill="{MUTED}">'
    '数据：185 万字金陵本全文 → 1,601 味药材 / 7,396 个结构化栏目 → 6,325 条 BIO 样本 → 13 类实体 / 12 类关系；'
    '冲突结案 78 条（真实冲突 39 / 低风险 26 / 待人工判断 7 / 等价异文 6）</text>')
add('</svg>')

out_dir = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "images")
os.makedirs(out_dir, exist_ok=True)
path = os.path.join(out_dir, "kg_overview.svg")
with open(path, "w", encoding="utf-8") as f:
    f.write("\n".join(p))
print("saved", path, os.path.getsize(path) // 1024, "KB")
