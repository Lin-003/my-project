#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
将《本草纲目_完整清洗版.txt》转换为结构化 JSON 文件。
每条记录为一种药物，包含：名称、类别、来源，以及各章节内容。
"""

import json
import re
import os

INPUT_FILE = "本草纲目_完整清洗版.txt"
OUTPUT_FILE = "本草纲目.json"


def is_chapter_header(line: str) -> bool:
    """判断是否为卷/部标题行（含页眉导航行）"""
    s = line.strip()
    # 标准格式: 水部第五卷, 水部第五卷 水之一
    if re.match(r'^\w+部第[一二三四五六七八九十百]+卷(?:\s+\w+之[一二三四五六七八九十]+)?$', s):
        return True
    # 页眉导航格式: 草部卷十四 草之三, 菜部二十八卷 菜之五
    if re.match(r'^\w+部卷[一二三四五六七八九十百\d]+(?:\s+\w+之[一二三四五六七八九十]+)?$', s):
        return True
    # 纲目导航格式: 纲目第七卷 土之一
    if re.match(r'^纲目第[一二三四五六七八九十百\d]+卷(?:\s+\w+之[一二三四五六七八九十]+)?$', s):
        return True
    return False


def is_skip_line(line: str) -> bool:
    """判断是否为应完全跳过的行"""
    s = line.strip()
    if not s:
        return True
    if s in ('简介', '目录'):
        return True
    if re.match(r'^凡[一二三四五六七八九十百]+种$', s):
        return True
    if re.match(r'^《.*本草.*》.*种', s):
        return True
    if re.match(r'^【附注】', s):
        return True
    if re.match(r'^\w+之[一二三四五六七八九十]+$', s):
        return True
    if re.match(r'^[天地人火金玉石草木谷菜果木虫鳞介禽兽]\w*类[一二三四五六七八九十百]+种[。]?$', s):
        return True
    # 页眉导航重复行（例如 草部卷十四 草之三）
    if re.match(r'^\w+部卷[一二三四五六七八九十百\d]+(?:\s+\w+之[一二三四五六七八九十]+)?$', s):
        return True
    # 纲目导航重复行（例如 纲目第七卷 土之一）
    if re.match(r'^纲目第[一二三四五六七八九十百\d]+卷(?:\s+\w+之[一二三四五六七八九十]+)?$', s):
        return True
    return False


def looks_like_medicine_name(line: str) -> bool:
    """判断一行文字是否像药材名称"""
    s = line.strip()
    if not s:
        return False
    if len(s) > 20:
        return False
    if re.search(r'[∶：。，；、！？《》（）【】]', s):
        return False
    if s.startswith('（') or s.startswith('('):
        return False
    if s.startswith('《'):
        return False
    if s.startswith('【'):
        return False
    if re.match(r'^[\u4e00-\u9fff]+曰', s):
        return False
    if re.match(r'^[\d一二三四五六七八九十百千万]+[种个条卷]', s):
        return False
    # 排除含"纲目"的导航行
    if '纲目' in s and ('卷' in s):
        return False
    # 排除 部+卷+之 的组合格式（导航行变体）
    if re.search(r'部卷[一二三四五六七八九十百\d]+', s):
        return False
    return True


def is_source_line(line: str) -> bool:
    """判断是否为单行药物来源"""
    s = line.strip()
    if s.startswith('（') and s.endswith('）'):
        return True
    return False


def is_source_start(line: str) -> bool:
    """判断是否为多行来源的起始行"""
    s = line.strip()
    if not s:
        return False
    if s.startswith('（') and not s.endswith('）'):
        return True
    return False


def extract_section_from_line(line: str):
    """
    从一行中提取章节标题和剩余内容。
    返回 (section_name, rest_text) 或 (None, line)
    例如: '【释名】（时珍曰）∶地气升为云...' → ('释名', '（时珍曰）∶地气升为云...')
          '【气味】咸，平，无毒。' → ('气味', '咸，平，无毒。')
    """
    s = line.strip()
    m = re.match(r'^【([^】]+)】(.*)', s)
    if m:
        section = m.group(1)
        rest = m.group(2).strip()
        return section, rest
    return None, line


def main():
    input_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), INPUT_FILE)
    output_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), OUTPUT_FILE)

    print(f"正在读取: {input_path}")
    with open(input_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()

    total = len(lines)
    print(f"总行数: {total}")

    # ============================================================
    # 第一步：将多行来源合并为单行
    # ============================================================
    merged_lines = []
    i = 0
    while i < total:
        line = lines[i].rstrip('\n').rstrip('\r')
        line_stripped = line.strip()

        if is_source_start(line_stripped):
            source_parts = [line_stripped]
            i += 1
            while i < total:
                next_line = lines[i].rstrip('\n').rstrip('\r').strip()
                source_parts.append(next_line)
                if '）' in next_line:
                    i += 1
                    break
                i += 1
            merged_source = ' '.join(source_parts)
            merged_lines.append(merged_source)
            continue

        merged_lines.append(line_stripped)
        i += 1

    print(f"来源合并后行数: {len(merged_lines)}")

    # ============================================================
    # 第二步：解析药物条目
    # ============================================================
    medicines = []
    current_medicine = None
    current_section = None
    current_section_lines = []
    current_category = ""

    idx = 0
    n = len(merged_lines)

    def save_section():
        nonlocal current_section, current_section_lines, current_medicine
        if current_medicine and current_section and current_section_lines:
            text = '\n'.join(current_section_lines).strip()
            if text:
                current_medicine[current_section] = text
        current_section_lines = []

    def finalize_medicine():
        nonlocal current_medicine, current_section, current_section_lines
        if current_medicine and current_medicine.get('name'):
            save_section()
            medicines.append(current_medicine)
        current_medicine = None
        current_section = None
        current_section_lines = []

    started = False

    while idx < n:
        line = merged_lines[idx].strip()

        # 跳过无关行
        if is_skip_line(line):
            idx += 1
            continue

        # 章节标题 - 更新类别
        if is_chapter_header(line):
            current_category = line
            started = True
            idx += 1
            continue

        # 序例内容，跳过
        if not started:
            idx += 1
            continue

        # 来源行
        if is_source_line(line):
            if current_medicine and not current_medicine.get('source'):
                src = line.strip('（）')
                src = src.replace('《', '').replace('》', '')
                current_medicine['source'] = src
            else:
                if current_section is not None and current_medicine is not None:
                    current_section_lines.append(line)
            idx += 1
            continue

        # 检查是否为内联章节标题（如【释名】xxx... 在同一行）
        sec_name, sec_rest = extract_section_from_line(line)
        if sec_name:
            save_section()
            current_section = sec_name
            current_section_lines = [sec_rest] if sec_rest else []
            idx += 1
            continue

        # 检查是否为新的药名
        if looks_like_medicine_name(line):
            is_new = False
            if idx + 1 < n:
                next_line = merged_lines[idx + 1].strip()
                if is_source_line(next_line) or is_source_start(next_line):
                    is_new = True
                else:
                    nsec, _ = extract_section_from_line(next_line)
                    if nsec:
                        is_new = True
                    # 跳过空行后看
                    elif idx + 2 < n:
                        nn = merged_lines[idx + 2].strip()
                        if not nn and idx + 3 < n:
                            nn = merged_lines[idx + 3].strip()
                        if is_source_line(nn) or is_source_start(nn):
                            is_new = True
                        else:
                            nns, _ = extract_section_from_line(nn)
                            if nns:
                                is_new = True

            if is_new:
                finalize_medicine()
                current_medicine = {
                    'name': line,
                    'category': current_category,
                }
                current_section = None
                current_section_lines = []
                idx += 1
                continue

        # 普通内容行
        if current_section is not None and current_medicine is not None:
            current_section_lines.append(line)

        idx += 1

    # 保存最后一个
    finalize_medicine()

    print(f"解析完成，共找到 {len(medicines)} 种药物")

    # ============================================================
    # 第三步：后处理 — 清理残余的导航行/无效条目
    # ============================================================
    def is_nav_artifact(name: str) -> bool:
        """判断药名是否为章节导航残余"""
        # 含"纲目"+"第X卷"的模式
        if re.search(r'纲目第[一二三四五六七八九十百\d]+卷', name):
            return True
        # "X部卷Y" 或 "X部Y卷" 含"之"的模式
        if re.search(r'部卷[一二三四五六七八九十百\d]+', name):
            return True
        if re.match(r'^\w+部第[一二三四五六七八九十百]+卷', name):
            return True
        if re.match(r'^\w+部[一二三四五六七八九十百]+卷', name):
            return True
        # "X部第Y卷 Z之W" 的导航格式
        if re.match(r'^\w+部第[一二三四五六七八九十百]+卷\s+\w+之[一二三四五六七八九十]+$', name):
            return True
        return False

    # 清理 + 去重
    cleaned = []
    seen_names = set()
    dup_count = 0
    nav_removed = 0
    for m in medicines:
        name = m.get('name', '')
        # 移除导航残余
        if is_nav_artifact(name):
            nav_removed += 1
            continue
        # 去重（保留第一个）
        if name in seen_names:
            dup_count += 1
            continue
        seen_names.add(name)
        cleaned.append(m)

    medicines = cleaned
    print(f"清理: 移除{nav_removed}条导航残余, 去重{dup_count}条")
    print(f"最终有效: {len(medicines)} 种药物")

    # ============================================================
    # 统计与输出
    # ============================================================
    sections_count = {}
    for med in medicines:
        for key in med:
            if key not in ('name', 'category', 'source'):
                sections_count[key] = sections_count.get(key, 0) + 1

    print("\n各章节统计:")
    for k, v in sorted(sections_count.items(), key=lambda x: -x[1]):
        print(f"  【{k}】: {v} 种")

    with open(output_path, 'w', encoding='utf-8') as f:
        json.dump(medicines, f, ensure_ascii=False, indent=2)

    size_mb = os.path.getsize(output_path) / 1024 / 1024
    print(f"\n已输出到: {output_path}")
    print(f"文件大小: {size_mb:.2f} MB")

    # 打印前几条样例
    print("\n--- 前5条样例 ---")
    for med in medicines[:5]:
        print(f"\n名称: {med['name']}")
        print(f"  类别: {med.get('category', '')}")
        print(f"  来源: {med.get('source', '')}")
        for k, v in med.items():
            if k not in ('name', 'category', 'source'):
                preview = v[:120].replace('\n', ' ')
                print(f"  【{k}】: {preview}{'...' if len(v) > 120 else ''}")

    # 各类别统计
    cat_count = {}
    for med in medicines:
        cat = med.get('category', '未知')
        match = re.search(r'(^\w+部)', cat)
        if match:
            cat_short = match.group(1)
            cat_count[cat_short] = cat_count.get(cat_short, 0) + 1
        else:
            cat_count['其他'] = cat_count.get('其他', 0) + 1

    print("\n各类别药物数量:")
    for cat, cnt in sorted(cat_count.items(), key=lambda x: -x[1]):
        print(f"  {cat}: {cnt}")
    total_all = sum(cat_count.values())
    print(f"\n总计: {total_all} 种")


if __name__ == '__main__':
    main()
