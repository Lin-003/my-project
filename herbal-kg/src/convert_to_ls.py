#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将本草纲目.json 转换为 Label Studio 可导入格式。

Label Studio JSON 格式要求:
  [
    {
      "data": {
        "text": "标注正文...",
        "meta": "可选元数据"  # 可扩展字段
      }
    }
  ]

输出两个版本:
  1. 本草纲目_labelstudio.json  — 合并所有章节为一段文本
  2. 本草纲目_labelstudio_split.json — 每个章节独立任务（适合精细标注）
"""

import json
import os

BASE = os.path.dirname(os.path.abspath(__file__))

with open(os.path.join(BASE, '本草纲目.json'), 'r', encoding='utf-8') as f:
    medicines = json.load(f)

# ============================================================
# 版本1: 每条药物为一个任务，合并所有章节
# ============================================================
tasks_v1 = []
for m in medicines:
    # 构建完整文本
    parts = []
    section_order = ['释名', '集解', '气味', '主治', '发明', '附方',
                     '校正', '修治', '正误', '附录']
    for sec in section_order:
        if sec in m:
            parts.append(f'【{sec}】{m[sec]}')
    # 其他非标准章节
    for k, v in m.items():
        if k not in ['name', 'category', 'source'] + section_order:
            parts.append(f'【{k}】{v}')

    full_text = '\n'.join(parts)

    task = {
        "data": {
            "text": full_text,
            "meta": json.dumps({
                "name": m.get('name', ''),
                "category": m.get('category', ''),
                "source": m.get('source', '')
            }, ensure_ascii=False)
        }
    }
    tasks_v1.append(task)

with open(os.path.join(BASE, '本草纲目_labelstudio.json'), 'w', encoding='utf-8') as f:
    json.dump(tasks_v1, f, ensure_ascii=False, indent=2)

print(f'版本1 [合并版]: {len(tasks_v1)} 条任务')
print(f'  输出: 本草纲目_labelstudio.json')

# ============================================================
# 版本2: 每条药物的每个章节独立为任务
# ============================================================
tasks_v2 = []
skip_sections = ['name', 'category', 'source']
for m in medicines:
    for k, v in m.items():
        if k in skip_sections:
            continue
        if not v or not v.strip():
            continue
        task = {
            "data": {
                "text": str(v),
                "meta": json.dumps({
                    "name": m.get('name', ''),
                    "category": m.get('category', ''),
                    "section": k
                }, ensure_ascii=False)
            }
        }
        tasks_v2.append(task)

with open(os.path.join(BASE, '本草纲目_labelstudio_split.json'), 'w', encoding='utf-8') as f:
    json.dump(tasks_v2, f, ensure_ascii=False, indent=2)

print(f'版本2 [拆分版]: {len(tasks_v2)} 条任务')
print(f'  输出: 本草纲目_labelstudio_split.json')

# ============================================================
# 统计概览
# ============================================================
v1_size = os.path.getsize(os.path.join(BASE, '本草纲目_labelstudio.json')) / 1024 / 1024
v2_size = os.path.getsize(os.path.join(BASE, '本草纲目_labelstudio_split.json')) / 1024 / 1024

print(f'\n文件大小:')
print(f'  合并版: {v1_size:.2f} MB')
print(f'  拆分版: {v2_size:.2f} MB')

print(f'\n导入 Label Studio 方法:')
print(f'  1. 打开 Label Studio 项目')
print(f'  2. 点击 Import → 选择 JSON 文件')
print(f'  3. 选择对应文件即可开始标注')
