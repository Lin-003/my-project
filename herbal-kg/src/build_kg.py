#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
《本草纲目》知识图谱构建工具 (优化版)
======================================
从标注数据构建 Neo4j 知识图谱，支持批量导入和多种数据源。

数据源:
  1. 本草纲目.json — 结构化全书数据 (药物名/类别/章节/气味/主治)
  2. prelabeled_labelstudio.json — 模型预标注数据
  3. Label Studio 导出 JSON — 人工校正后的标注

KG Schema (对齐申请书):
  Node: Herb, Alias, Property, Meridian, Indication, Formula,
        Origin, ProcessingMethod, Part, Harvest, Person, Book, Category

  Relation:
    Herb -[:HAS_ALIAS]-> Alias
    Herb -[:HAS_PROPERTY]-> Property
    Herb -[:HAS_MERIDIAN]-> Meridian
    Herb -[:HAS_INDICATION]-> Indication
    Herb -[:HAS_FORMULA]-> Formula
    Herb -[:HAS_ORIGIN]-> Origin
    Herb -[:HAS_PROCESSING]-> ProcessingMethod
    Herb -[:HAS_PART]-> Part
    Herb -[:HAS_HARVEST]-> Harvest
    Herb -[:BELONGS_TO]-> Category
    Formula -[:CONTAINS]-> Herb
    Herb -[:CITED_BY]-> Person
    Person -[:PRESCRIBED]-> Formula
    Herb -[:MENTIONED_IN]-> Book

用法:
  python build_kg.py                      # 直接导入 Neo4j
  python build_kg.py --dry-run            # 预览不导入
  python build_kg.py --input corrections.json  # 使用校正后数据
  python build_kg.py --dump output.cypher # 导出 Cypher 脚本
"""

import json
import os
import re
import sys
import hashlib
import argparse
from collections import defaultdict, Counter

# 保证 Windows 控制台 (GBK) 也能输出 emoji/中文
if sys.stdout and sys.stdout.encoding and sys.stdout.encoding.lower() not in ('utf-8', 'utf8'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        pass

BASE = os.path.dirname(os.path.abspath(__file__))


def resolve_annotation_path(base_dir=None):
    """优先使用已修正的 BIO 金标准数据；若不存在则回退到预标注结果。"""
    base = base_dir or BASE
    for candidate in (
        os.path.join(base, 'corrected_bio.json'),
        os.path.join(base, 'labeled_bio.json'),
        os.path.join(base, 'prelabeled_labelstudio.json'),
    ):
        if os.path.exists(candidate):
            return candidate
    return os.path.join(base, 'prelabeled_labelstudio.json')


# ============================================================
# Neo4j 连接配置
# ============================================================
NEO4J_URI = "bolt://localhost:7687"
NEO4J_USER = "neo4j"
NEO4J_PASSWORD = "bencao123"

# ============================================================
# 图谱 Schema 定义
# ============================================================
ENTITY_TYPE_MAP = {
    'HERB':        {'node': 'Herb',             'rel': 'HAS_PROPERTY',      'target': 'Property'},
    'ALIAS':       {'node': 'Alias',            'rel': 'HAS_ALIAS',         'target': None},
    'PROPERTY':    {'node': 'Property',         'rel': 'HAS_PROPERTY',      'target': None},
    'MERIDIAN':    {'node': 'Meridian',         'rel': 'HAS_MERIDIAN',      'target': None},
    'INDICATION':  {'node': 'Indication',       'rel': 'HAS_INDICATION',    'target': None},
    'FORMULA':     {'node': 'Formula',          'rel': 'HAS_FORMULA',       'target': None},
    'ORIGIN':      {'node': 'Origin',           'rel': 'HAS_ORIGIN',        'target': None},
    'PROCESSING':  {'node': 'ProcessingMethod', 'rel': 'HAS_PROCESSING',    'target': None},
    'PART':        {'node': 'Part',             'rel': 'HAS_PART',          'target': None},
    'HARVEST':     {'node': 'Harvest',          'rel': 'HAS_HARVEST',       'target': None},
    'PERSON':      {'node': 'Person',           'rel': 'CITED_BY',          'target': None},
    'BOOK':        {'node': 'Book',             'rel': 'MENTIONED_IN',      'target': None},
}

RELATION_ENDPOINTS = {
    'CONTAINS': ('Formula', 'Herb'),
    'SYNERGIZES_WITH': ('Herb', 'Herb'),
    'INTERACTS_WITH': ('Herb', 'Drug'),
    'TREATS_PATTERN': ('Formula', 'Pattern'),
    'DERIVED_FROM': ('Formula', 'Formula'),
    'CITED_IN': ('Formula', 'ClassicalText'),
    'DIFFERENTIAL_WITH': ('Pattern', 'Pattern'),
    'ON_MERIDIAN': ('Acupoint', 'Meridian'),
    'TREATS': ('Acupoint', 'Pattern'),
    'PAIRED_WITH': ('Meridian', 'Meridian'),
}


def file_sha256(path, chunk_size=1 << 20):
    """计算源文件 SHA-256，用于绑定证据版本。"""
    digest = hashlib.sha256()
    with open(path, 'rb') as fh:
        for chunk in iter(lambda: fh.read(chunk_size), b''):
            digest.update(chunk)
    return digest.hexdigest()


def make_evidence(chars, section, start, end, source_file, source_sha256):
    """把 BIO 跨度打包成可回查的证据记录。"""
    return {
        'start': start,
        'end': end,
        'section': section or '',
        'snippet': ''.join(chars[max(0, start - 8):min(len(chars), end + 8)]),
        'source_file': source_file,
        'source_sha256': source_sha256,
    }


def review_reasons(evidence_list, value=None):
    """标注质量启发式：单字实体、同栏目内重复触发。只标记，不静默丢弃。"""
    reasons = []
    if not evidence_list:
        return reasons
    first = evidence_list[0]
    is_single = (len(value) == 1) if value is not None else (first.get('end', 0) - first.get('start', 0) == 1)
    if is_single:
        reasons.append('single_char')
    per_section = Counter(ev.get('section', '') for ev in evidence_list)
    if any(count > 1 for count in per_section.values()):
        reasons.append('repeated_in_section')
    return reasons


class KnowledgeGraphBuilder:
    """知识图谱构建器"""

    def __init__(self, dry_run=False, dump_path=None, password=None, quality_policy='mark'):
        self.dry_run = dry_run
        self.dump_path = dump_path
        self.driver = None
        self._password = password or NEO4J_PASSWORD
        self.quality_policy = quality_policy
        self.annotation_source = ''
        self.annotation_sha256 = ''
        self.quality_flags = Counter()

        # 图谱数据容器
        self.herbs = {}           # {name: {category, section, text}}
        self.entities = defaultdict(lambda: defaultdict(Counter))  # {herb_name: {type: {value: count}}}
        self.evidence = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))  # {herb: {type: {value: [evidence]}}}
        self.relations = []       # [(from, rel, to, props)]
        self.nodes = {}           # {label: {name: properties}}

        # 统计
        self.stats = {
            'herb_nodes': 0,
            'entity_nodes': defaultdict(int),
            'relations': defaultdict(int),
        }

        # Cypher 输出缓存
        self.cypher_lines = []

        if not self.dry_run and not self.dump_path:
            self._connect_neo4j()

    def _connect_neo4j(self):
        """连接 Neo4j"""
        try:
            from neo4j import GraphDatabase
            self.driver = GraphDatabase.driver(
                NEO4J_URI, auth=(NEO4J_USER, self._password)
            )
            self.driver.verify_connectivity()
            print("✅ Neo4j 连接成功")
        except Exception as e:
            print(f"❌ Neo4j 连接失败: {e}")
            print("   请确认 Neo4j 已启动，或使用 --dry-run 预览")
            raise

    def load_structured_data(self, json_path):
        """加载结构化全书数据 (本草纲目.json)"""
        print(f"\n 加载结构化数据: {os.path.basename(json_path)}")
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        # 兼容 dict 和 list 格式
        if isinstance(data, dict):
            items = [{'name': k, **v} for k, v in data.items()]
        else:
            items = data

        for info in items:
            drug_name = info.get('name', '').strip()
            if not drug_name:
                continue

            if drug_name not in self.herbs:
                self.herbs[drug_name] = {
                    'category': info.get('category', '未知'),
                    'sections': {},
                }

            # 提取各章节文本
            section_keys = ['释名', '集解', '气味', '主治', '发明', '正误', '附方',
                           '修治', '附录', '校正', '主治 【附方】', '释名、集解',
                           '附诸药酒方', '出产', '时珍曰', '解集', '主冶']
            for key in section_keys:
                text = info.get(key, '')
                if text and text.strip():
                    self.herbs[drug_name]['sections'][key] = text

        print(f"  加载: {len(self.herbs)} 种药物, {sum(len(h['sections']) for h in self.herbs.values())} 个章节")

    def load_annotations(self, json_path):
        """加载标注数据 (预标注、Label Studio 导出、或修正后的 BIO 金标准)"""
        source_name = os.path.basename(json_path)
        source_sha256 = file_sha256(json_path)
        self.annotation_source = source_name
        self.annotation_sha256 = source_sha256
        print(f"\n️  加载标注数据: {source_name} (sha256={source_sha256[:12]}…)")
        with open(json_path, 'r', encoding='utf-8') as f:
            data = json.load(f)

        if not isinstance(data, list):
            print(f"  跳过：输入不是列表数据")
            return 0

        loaded = 0
        for item in data:
            if not isinstance(item, dict):
                continue

            meta = item.get('meta', {})
            if isinstance(meta, str):
                try:
                    meta = json.loads(meta)
                except json.JSONDecodeError:
                    meta = {}

            drug_name = meta.get('name', '').strip()
            if not drug_name and 'data' in item and isinstance(item['data'], dict):
                meta_str = item['data'].get('meta', '{}')
                if isinstance(meta_str, str):
                    try:
                        meta = json.loads(meta_str)
                    except json.JSONDecodeError:
                        meta = {}
                elif isinstance(meta_str, dict):
                    meta = meta_str
                drug_name = meta.get('name', '').strip()

            if not drug_name:
                continue

            if 'chars' in item and 'labels' in item:
                chars = list(item.get('chars', []))
                labels = item.get('labels', [])
                if len(chars) != len(labels):
                    continue
                current_type = None
                current_start = None
                value_chars = []

                def flush_entity(end_idx):
                    nonlocal current_type, current_start, value_chars
                    if current_type is not None and current_start is not None:
                        value = ''.join(chars[current_start:end_idx]).strip()
                        if value:
                            etype = 'ALIAS' if current_type == 'HERB' else current_type
                            if not (etype == 'ALIAS' and value == drug_name):
                                evidence = make_evidence(
                                    chars, meta.get('section', ''), current_start, end_idx,
                                    source_name, source_sha256,
                                )
                                self.evidence[drug_name][etype][value].append(evidence)
                                self.entities[drug_name][etype][value] += 1
                    current_type = None
                    current_start = None
                    value_chars = []

                for idx, label in enumerate(labels):
                    if label.startswith('B-'):
                        flush_entity(idx)
                        current_type = label[2:]
                        current_start = idx
                    elif label.startswith('I-'):
                        if current_type is None or current_type != label[2:]:
                            flush_entity(idx)
                            current_type = label[2:]
                            current_start = idx
                    elif label == 'O':
                        flush_entity(idx)

                flush_entity(len(labels))
                if meta.get('category'):
                    self.herbs.setdefault(drug_name, {'category': meta.get('category', '未知'), 'sections': {}})
                loaded += 1
                continue

            # 确定数据源: annotations (校正) 或 predictions (预标注)
            results = []
            if 'annotations' in item and item['annotations']:
                for ann in item['annotations']:
                    if 'result' in ann:
                        results.extend(ann['result'])
            elif 'predictions' in item and item['predictions']:
                for pred in item['predictions']:
                    if 'result' in pred:
                        results.extend(pred['result'])

            if not results:
                continue

            data_obj = item.get('data', {})
            data_text = data_obj.get('text', '') if isinstance(data_obj, dict) else ''
            chars = list(data_text)
            for r in results:
                val = r.get('value', {})
                labels = val.get('labels', [])
                if not labels:
                    continue
                etype = labels[0]
                value = val.get('text', '').strip()
                if not value:
                    continue

                etype = 'ALIAS' if etype == 'HERB' else etype
                if etype == 'ALIAS' and value == drug_name:
                    continue
                start = int(val.get('start', 0) or 0)
                end = int(val.get('end', 0) or 0)
                if chars and end > start:
                    evidence = make_evidence(chars, meta.get('section', ''), start, end,
                                             source_name, source_sha256)
                else:
                    evidence = {
                        'start': start, 'end': end, 'section': meta.get('section', ''),
                        'snippet': value, 'source_file': source_name,
                        'source_sha256': source_sha256,
                    }
                self.evidence[drug_name][etype][value].append(evidence)
                self.entities[drug_name][etype][value] += 1

            loaded += 1

        print(f"  加载: {loaded} 条有标注的任务")
        return loaded

    def load_supplemental_data(self, data_dir):
        """加载结构化经脉、方剂、证候、穴位和相互作用数据。"""
        herb_path = next((p for p in (os.path.join(data_dir, 'herbs.json'),
                                      os.path.join(data_dir, 'herbs.json.crdownload'))
                          if os.path.exists(p)), None)
        herb_keys = {}
        if herb_path:
            with open(herb_path, 'r', encoding='utf-8') as f:
                herb_text = f.read()
            try:
                herb_data = json.loads(herb_text)
            except json.JSONDecodeError:
                # .crdownload 可能只缺少最后一个未完成对象，保留前面的完整记录。
                last_complete = herb_text.rfind('}')
                herb_data = json.loads(herb_text[:last_complete + 1] + ']')
            herb_keys = {item['key']: item['name_zh'] for item in herb_data}

        def add_node(label, key, props):
            name = props.pop('name', key)
            self._add_node(label, name, {k: v for k, v in props.items()
                                         if isinstance(v, (str, int, float, bool))})
            return name

        def herb_name(key):
            return herb_keys.get(key, key)

        path = os.path.join(data_dir, 'meridians.json')
        meridian_names = {}
        with open(path, 'r', encoding='utf-8') as f:
            for item in json.load(f):
                meridian_names[item['key']] = add_node('Meridian', item['key'], {
                    'name': item['name_zh'], 'name_en': item.get('name_en', ''),
                    'abbreviation': item.get('abbreviation', ''),
                    'element': item.get('element', ''),
                    'description': item.get('description_zh', ''),
                })

        with open(os.path.join(data_dir, 'formulas.json'), 'r', encoding='utf-8') as f:
            formulas = json.load(f)
        formula_names = {}
        for item in formulas:
            formula = formula_names[item['key']] = add_node('Formula', item['key'], {
                'name': item['name_zh'], 'name_en': item.get('name_en', ''),
                'category': item.get('category', ''),
                'subcategory': item.get('subcategory', ''),
                'description': item.get('description_zh', ''),
            })
            for component in item.get('composition', []):
                herb = herb_name(component['herb_key'])
                self._add_node('Herb', herb, {})
                self._add_relation(formula, 'CONTAINS', herb, {
                    'role': component.get('role', ''),
                    'dosage': component.get('dosage', ''),
                })

        with open(os.path.join(data_dir, 'patterns.json'), 'r', encoding='utf-8') as f:
            patterns = json.load(f)
        pattern_names = {}
        for item in patterns:
            pattern_names[item['key']] = add_node('Pattern', item['key'], {
                'name': item['name_zh'], 'name_en': item.get('name_en', ''),
                'category': item.get('category', ''),
                'description': item.get('description_zh', ''),
            })

        acupoint_names = {}
        with open(os.path.join(data_dir, 'acupoints.json'), 'r', encoding='utf-8') as f:
            for item in json.load(f):
                acupoint_names[item['key']] = add_node('Acupoint', item['key'], {
                    'name': item['name_zh'], 'code': item.get('code', ''),
                    'description': item.get('description_zh', ''),
                })

        text_names = {}
        with open(os.path.join(data_dir, 'classical_texts.json'), 'r', encoding='utf-8') as f:
            for item in json.load(f):
                text_names[item['key']] = add_node('ClassicalText', item['key'], {
                    'name': item['title_zh'], 'name_en': item.get('title_en', ''),
                    'dynasty': item.get('dynasty_zh', ''),
                })

        with open(os.path.join(data_dir, 'relationships.json'), 'r', encoding='utf-8') as f:
            rels = json.load(f)
        for item in rels.get('herb_enters_meridian', []):
            for meridian in item.get('meridians', []):
                self._add_relation(herb_name(item['herb']), 'HAS_MERIDIAN',
                                   meridian_names.get(meridian, meridian), {})
        for item in rels.get('herb_in_formula', []):
            self._add_relation(formula_names.get(item['formula'], item['formula']),
                               'CONTAINS', herb_name(item['herb']), {
                'role': item.get('role', ''), 'dosage': item.get('dosage', ''),
            })
        for item in rels.get('herb_synergizes_with', []):
            self._add_relation(herb_name(item['a']), 'SYNERGIZES_WITH',
                               herb_name(item['b']), {'name': item.get('name', '')})
        for item in rels.get('formula_treats_pattern', []):
            self._add_relation(formula_names.get(item['formula'], item['formula']),
                               'TREATS_PATTERN', pattern_names.get(item['pattern'], item['pattern']), {})
        for item in rels.get('formula_derived_from', []):
            self._add_relation(formula_names.get(item['child'], item['child']),
                               'DERIVED_FROM', formula_names.get(item['parent'], item['parent']),
                               {'rationale': item.get('rationale', '')})
        for item in rels.get('formula_cited_in_text', []):
            self._add_relation(formula_names.get(item['formula'], item['formula']),
                               'CITED_IN', text_names.get(item['text'], item['text']), {})
        for item in rels.get('pattern_differential_with', []):
            self._add_relation(pattern_names.get(item['a'], item['a']), 'DIFFERENTIAL_WITH',
                               pattern_names.get(item['b'], item['b']),
                               {'description': item.get('description', '')})
        for item in rels.get('acupoint_on_meridian', []):
            self._add_relation(acupoint_names.get(item['acupoint'], item['acupoint']),
                               'ON_MERIDIAN', meridian_names.get(item['meridian'], item['meridian']), {})
        for item in rels.get('acupoint_treats_pattern', []):
            self._add_relation(acupoint_names.get(item['acupoint'], item['acupoint']),
                               'TREATS', pattern_names.get(item['pattern'], item['pattern']), {})
        for item in rels.get('meridian_paired_with', []):
            self._add_relation(meridian_names.get(item['a'], item['a']), 'PAIRED_WITH',
                               meridian_names.get(item['b'], item['b']), {})

        with open(os.path.join(data_dir, 'interactions.json'), 'r', encoding='utf-8') as f:
            interactions = json.load(f).get('herb_drug_interactions', [])
        for item in interactions:
            drug = item.get('drug_class_zh') or item.get('drug_class', '')
            self._add_node('Drug', drug, {'name_en': item.get('drug_class', '')})
            for key in item.get('herb_keys', []):
                self._add_relation(herb_name(key), 'INTERACTS_WITH', drug, {
                    'severity': item.get('severity', ''),
                    'mechanism': item.get('mechanism_zh', ''),
                    'recommendation': item.get('clinical_recommendation_zh', ''),
                    'source': '；'.join(item.get('sources', [])),
                })

        print(f"  补充数据: {len(formulas)} 个方剂, {len(patterns)} 个证候, "
              f"{len(self.nodes.get('Meridian', {}))} 条经脉, "
              f"{len(self.nodes.get('Acupoint', {}))} 个穴位, "
              f"{len(interactions)} 条相互作用")

    def build_graph(self):
        """构建完整图谱数据结构"""
        print(f"\n 构建图谱...")

        herb_count = len(self.herbs)
        processed = 0

        for herb_name, herb_info in self.herbs.items():
            processed += 1
            if processed % 500 == 0 or processed == herb_count:
                print(f"  处理药物: {processed}/{herb_count} ({processed/herb_count*100:.0f}%)")

            category = herb_info.get('category', '未知')

            # 创建 Herb 节点
            self._add_node('Herb', herb_name, {
                'category': category,
                'sections': '、'.join(herb_info['sections'].keys()),
                'annotation_source': self.annotation_source,
                'annotation_sha256': self.annotation_sha256,
            })
            self.stats['herb_nodes'] += 1

            # 关系: Herb -> Category
            if category and category != '未知':
                self._add_node('Category', category, {})
                self._add_relation(herb_name, 'BELONGS_TO', category, {})

            # 从标注数据建立关系和节点
            herb_entities = self.entities.get(herb_name, {})

            for etype, values in herb_entities.items():
                mapping = ENTITY_TYPE_MAP.get(etype)
                if not mapping:
                    continue

                node_label = mapping['node']
                target_label = mapping['target']
                rel_name = mapping['rel']

                for value, count in values.most_common(100):  # 最多取100个值
                    # 清理值
                    value = value.strip()
                    if not value or len(value) < 1:
                        continue

                    evidences = self.evidence[herb_name][etype][value]
                    reasons = review_reasons(evidences, value)
                    if self.quality_policy == 'drop' and 'single_char' in reasons:
                        self.quality_flags['dropped_single_char'] += 1
                        continue
                    status = 'needs_review' if reasons else 'unreviewed'
                    primary = evidences[0] if evidences else {}
                    node_props = {
                        'frequency': count,
                        'evidence_source': self.annotation_source,
                        'evidence_sha256': self.annotation_sha256,
                        'evidence_count': len(evidences),
                        'status': status,
                    }
                    rel_props = {
                        'evidence_id': f"{herb_name}|{etype}|{value}|{primary.get('start', 0)}",
                        'start': primary.get('start', 0),
                        'end': primary.get('end', 0),
                        'section': primary.get('section', ''),
                        'snippet': primary.get('snippet', ''),
                        'source_file': primary.get('source_file', self.annotation_source),
                        'source_sha256': primary.get('source_sha256', self.annotation_sha256),
                        'status': status,
                        'evidence_count': len(evidences),
                        'evidence_json': json.dumps(evidences, ensure_ascii=False),
                    }
                    if reasons:
                        reason_text = ','.join(reasons)
                        node_props['review_reason'] = reason_text
                        rel_props['review_reason'] = reason_text
                        self.quality_flags.update(reasons)

                    # 创建实体节点
                    self._add_node(node_label, value, node_props)

                    # 所有药物实体关系统一从 Herb 指向实体节点。
                    self._add_relation(herb_name, rel_name, value, rel_props)

                    self.stats['entity_nodes'][node_label] += 1
                    self.stats['relations'][rel_name] += 1

            # 从结构化数据的文本中提取方剂关系 (FORMULA -> Herb)
            self._extract_formula_herb_relations(herb_name, herb_info)

        self._deduplicate()

        print(f"\n   构建完成:")
        print(f"     药物节点:   {self.stats['herb_nodes']}")
        for label, count in sorted(self.stats['entity_nodes'].items()):
            print(f"     {label}: {count}")
        print(f"     总节点:     {self.stats['herb_nodes'] + sum(self.stats['entity_nodes'].values())}")
        print(f"     总关系:     {sum(self.stats['relations'].values())}")
        if self.quality_flags:
            flags = '、'.join(f"{k}={v}" for k, v in sorted(self.quality_flags.items()))
            print(f"     质量标记:   {flags} (策略={self.quality_policy})")

    def _add_node(self, label, name, props):
        """添加节点（去重）"""
        if label not in self.nodes:
            self.nodes[label] = {}
        node_id = f"{label}:{name}"
        if name not in self.nodes[label]:
            self.nodes[label][name] = props
        else:
            # 合并属性
            self.nodes[label][name].update(props)

    def _add_relation(self, from_name, rel, to_name, props):
        """添加关系"""
        self.relations.append((from_name, rel, to_name, props))

    def _deduplicate(self):
        """去重关系"""
        seen = set()
        unique = []
        for s, r, t, p in self.relations:
            key = (s, r, t)
            if key not in seen:
                seen.add(key)
                unique.append((s, r, t, p))
        self.relations = unique
        print(f"  去重后关系: {len(self.relations)}")

    def _extract_formula_herb_relations(self, herb_name, herb_info):
        """从附方文本中提取方剂-药物关系"""
        for section, text in herb_info.get('sections', {}).items():
            if section in ('附方', '附方old', '附方new'):
                # 提取方名
                formulas = re.findall(r'([\u4e00-\u9fff]{2,6}(?:汤|丸|散|膏|丹|饮|剂|煎))', text)
                for f_name in formulas:
                    self._add_node('Formula', f_name, {})
                    self._add_relation(herb_name, 'HAS_FORMULA', f_name, {})
                    self.stats['entity_nodes']['Formula'] += 1
                    self.stats['relations']['HAS_FORMULA'] += 1

    def import_to_neo4j(self, batch_size=2000):
        """批量导入 Neo4j"""
        if self.dry_run:
            self._print_summary()
            return

        if self.dump_path:
            self._dump_cypher()
            return

        print(f"\n 开始导入 Neo4j...")

        # 创建索引
        self._create_indexes()

        # 批量创建节点
        print(f"\n  创建节点...")
        all_nodes = [(label, name, props) for label, names in self.nodes.items()
                     for name, props in names.items()]

        for i in range(0, len(all_nodes), batch_size):
            batch = all_nodes[i:i+batch_size]
            self._batch_create_nodes(batch)
            if (i + batch_size) % 5000 == 0:
                print(f"    节点: {min(i+batch_size, len(all_nodes))}/{len(all_nodes)}")

        print(f"    节点完成: {len(all_nodes)} 个")

        self._refresh_property_relationships(batch_size)

        # 批量创建关系
        print(f"\n  创建关系...")
        for i in range(0, len(self.relations), batch_size):
            batch = self.relations[i:i+batch_size]
            self._batch_create_relations(batch)
            if (i + batch_size) % 5000 == 0:
                print(f"    关系: {min(i+batch_size, len(self.relations))}/{len(self.relations)}")

        print(f"    关系完成: {len(self.relations)} 条")
        self._remove_orphan_property_nodes()
        self._verify_import(batch_size)

        self._print_summary()
        print(f"\n✅ 知识图谱导入完成!")
        print(f"   Neo4j Browser: http://localhost:7474")

    def _refresh_property_relationships(self, batch_size=2000):
        """只刷新本次输入药材的性质关系，移除已被金标准修正的旧边。"""
        herb_names = sorted(self.herbs)
        query = """
        UNWIND $names AS name
        MATCH (h:Herb {name: name})-[r:HAS_PROPERTY]->()
        DELETE r
        """
        removed = 0

        with self.driver.session() as session:
            for offset in range(0, len(herb_names), batch_size):
                result = session.run(
                    query,
                    names=herb_names[offset:offset + batch_size],
                )
                removed += result.consume().counters.relationships_deleted

        print(f"\n  刷新旧性质关系: 删除 {removed} 条")

    def _remove_orphan_property_nodes(self):
        """删除关系刷新后不再连接任何节点的性质节点。"""
        with self.driver.session() as session:
            result = session.run("MATCH (p:Property) WHERE NOT (p)--() DELETE p")
            removed = result.consume().counters.nodes_deleted
        print(f"  清理孤立性质节点: 删除 {removed} 个")

    def _verify_import(self, batch_size=2000):
        """核对本次导入的节点和关系是否都能在数据库中找到。"""
        missing = []
        print("\n  核验数据库写入...")

        with self.driver.session() as session:
            for label, nodes in sorted(self.nodes.items()):
                names = list(nodes)
                matched = 0
                query = f"""
                UNWIND $names AS name
                MATCH (n:{label} {{name: name}})
                RETURN count(DISTINCT n.name) AS matched
                """
                for offset in range(0, len(names), batch_size):
                    result = session.run(query, names=names[offset:offset + batch_size])
                    matched += result.single()["matched"]
                print(f"    {label}: {matched}/{len(names)}")
                if matched != len(names):
                    missing.append(f"{label} 节点 {matched}/{len(names)}")

            relations_by_type = defaultdict(list)
            for relation_id, (from_name, rel_type, to_name, _) in enumerate(self.relations):
                relations_by_type[rel_type].append({
                    'id': relation_id,
                    'from': from_name,
                    'to': to_name,
                })

            for rel_type, rows in sorted(relations_by_type.items()):
                from_label, to_label = self._relation_labels(rel_type)
                query = f"""
                UNWIND $rows AS row
                MATCH (a:{from_label} {{name: row.from}})
                MATCH (b:{to_label} {{name: row.to}})
                OPTIONAL MATCH (a)-[r:{rel_type}]->(b)
                RETURN count(DISTINCT CASE WHEN r IS NOT NULL THEN row.id END) AS matched
                """
                matched = 0
                for offset in range(0, len(rows), batch_size):
                    result = session.run(query, rows=rows[offset:offset + batch_size])
                    matched += result.single()["matched"]
                print(f"    {rel_type}: {matched}/{len(rows)}")
                if matched != len(rows):
                    missing.append(f"{rel_type} 关系 {matched}/{len(rows)}")

        if missing:
            raise RuntimeError("Neo4j 导入核验未通过：" + "；".join(missing))
        print("  数据库核验通过")

    def _create_indexes(self):
        """创建索引加速查询"""
        labels = set(self.nodes)
        for endpoints in RELATION_ENDPOINTS.values():
            labels.update(endpoints)

        for label in sorted(labels):
            self._run_cypher(
                f"CREATE INDEX IF NOT EXISTS FOR (n:{label}) ON (n.name)"
            )

    def _batch_create_nodes(self, nodes):
        """批量创建节点"""
        # 按 label 分组
        by_label = defaultdict(list)
        for label, name, props in nodes:
            by_label[label].append((name, props))

        for label, items in by_label.items():
            # 使用 UNWIND 批量创建
            rows = [{'name': name, **props} for name, props in items]
            cypher = f"""
            UNWIND $rows AS row
            MERGE (n:{label} {{name: row.name}})
            SET n += row
            """
            self._run_cypher(cypher, {'rows': rows})

    def _batch_create_relations(self, relations):
        """批量创建关系"""
        # 按关系类型分组
        by_rel = defaultdict(list)
        for from_name, rel, to_name, props in relations:
            by_rel[rel].append((from_name, rel, to_name, props))

        for rel_type, items in by_rel.items():
            # 进一步按 (from_label, to_label) 分组
            # 使用更通用的方式
            rows = [{'from': s, 'to': t, **p} for s, r, t, p in items]

            from_label, to_label = self._relation_labels(rel_type)

            cypher = f"""
            UNWIND $rows AS row
            MATCH (a:{from_label} {{name: row.from}})
            MATCH (b:{to_label} {{name: row.to}})
            MERGE (a)-[r:{rel_type}]->(b)
            SET r += row
            """
            self._run_cypher(cypher, {'rows': rows})

    @staticmethod
    def _relation_labels(rel_type):
        """根据关系类型返回两端节点标签。"""
        endpoint = RELATION_ENDPOINTS.get(rel_type)
        if endpoint:
            return endpoint

        for mapping in ENTITY_TYPE_MAP.values():
            if mapping['rel'] == rel_type:
                return 'Herb', mapping.get('target') or mapping['node']

        return {
            'BELONGS_TO': ('Herb', 'Category'),
            'MENTIONED_IN': ('Herb', 'Book'),
            'PRESCRIBED': ('Person', 'Formula'),
            'HAS_FORMULA': ('Herb', 'Formula'),
        }.get(rel_type, ('Herb', 'Herb'))

    @staticmethod
    def _cypher_value(value):
        """将 Python 属性值序列化为 Cypher 字面量。"""
        if value is None:
            return 'null'
        if value is True:
            return 'true'
        if value is False:
            return 'false'
        if isinstance(value, str):
            escaped = (value.replace('\\', '\\\\').replace("'", "\\'")
                       .replace('\r', '\\r').replace('\n', '\\n').replace('\t', '\\t'))
            return f"'{escaped}'"
        if isinstance(value, (int, float)):
            return repr(value)
        if isinstance(value, (list, tuple)):
            return '[' + ', '.join(KnowledgeGraphBuilder._cypher_value(item) for item in value) + ']'
        if isinstance(value, dict):
            pairs = (f"{key}: {KnowledgeGraphBuilder._cypher_value(item)}"
                     for key, item in value.items())
            return '{' + ', '.join(pairs) + '}'
        return KnowledgeGraphBuilder._cypher_value(str(value))

    def _run_cypher(self, cypher, params=None):
        """执行 Cypher 语句"""
        if not self.driver:
            return

        with self.driver.session() as session:
            try:
                if params:
                    result = session.run(cypher, **self._convert_params(params))
                else:
                    result = session.run(cypher)
                result.consume()
            except Exception as e:
                # 只在非索引错误时报错
                if 'already exists' not in str(e) and 'equivalent' not in str(e):
                    raise

    def _convert_params(self, params):
        """转换参数格式 (Neo4j Python driver 需要展开)"""
        if isinstance(params, dict):
            return params
        return {'params': params}

    def _print_summary(self):
        """打印图谱摘要"""
        node_counts = {label: len(nodes) for label, nodes in self.nodes.items()}
        relation_counts = Counter(rel for _, rel, _, _ in self.relations)
        print(f"\n{'='*60}")
        print(f"   知识图谱概要")
        print(f"{'='*60}")
        print(f"  节点总数:  {sum(node_counts.values())}")
        for label, count in sorted(node_counts.items(), key=lambda x: -x[1]):
            display_label = 'Herb (药物)' if label == 'Herb' else label
            print(f"    {display_label:<20s} {count:>6d}")
        print(f"  关系总数:  {sum(relation_counts.values())}")
        for rel, count in sorted(relation_counts.items(), key=lambda x: -x[1]):
            print(f"    {rel:<20s} {count:>6d}")

        # 示例查询
        print(f"\n  ── 推荐查询 ──")
        print(f'''
  -- 查看人参的全部信息
  MATCH (h:Herb {{name: '人参'}})-[r]->(n)
  RETURN type(r), n.name LIMIT 50

  -- 找治咳嗽的药
  MATCH (h:Herb)-[:HAS_INDICATION]->(i:Indication)
  WHERE i.name CONTAINS '咳嗽'
  RETURN h.name, collect(i.name)

  -- 性温归肺经的药物
  MATCH (h:Herb)-[:HAS_PROPERTY]->(p:Property)
  MATCH (h)-[:HAS_MERIDIAN]->(m:Meridian {{name: '肺经'}})
  WHERE p.name CONTAINS '温'
  RETURN h.name, h.category, p.name
''')

    def _dump_cypher(self):
        """导出为 Cypher 脚本文件"""
        print(f"\n 导出 Cypher 脚本到: {self.dump_path}")
        lines = []

        # 先建索引，避免批量 MERGE 节点时反复扫描全图。
        lines.append("// ===== 索引 =====")
        for label in sorted(self.nodes):
            lines.append(f"CREATE INDEX IF NOT EXISTS FOR (n:{label}) ON (n.name);")

        # 节点
        lines.append("// ===== 节点创建 =====")
        for label, names in self.nodes.items():
            for name, props in names.items():
                node_key = self._cypher_value(name)
                node_props = self._cypher_value(props)
                lines.append(f"MERGE (n:{label} {{name: {node_key}}}) SET n += {node_props};")

        # 清除当前输入药材的旧性质边，避免保留金标准已修正的关系。
        herb_names = self._cypher_value(sorted(self.herbs))
        lines.append("\n// ===== 清理当前药材旧性质关系 =====")
        lines.append(
            f"UNWIND {herb_names} AS herb_name "
            "MATCH (h:Herb {name: herb_name})-[r:HAS_PROPERTY]->() DELETE r;"
        )

        # 关系
        lines.append("\n// ===== 关系创建 =====")
        for from_name, rel, to_name, props in self.relations:
            from_label, to_label = self._relation_labels(rel)
            safe_from = self._cypher_value(from_name)
            safe_to = self._cypher_value(to_name)
            rel_props = self._cypher_value(props)
            lines.append(
                f"MATCH (a:{from_label} {{name: {safe_from}}}), "
                f"(b:{to_label} {{name: {safe_to}}}) "
                f"MERGE (a)-[r:{rel}]->(b) SET r += {rel_props};"
            )
        lines.append("\n// ===== 清理孤立性质节点 =====")
        lines.append("MATCH (p:Property) WHERE NOT (p)--() DELETE p;")

        with open(self.dump_path, 'w', encoding='utf-8') as f:
            f.write('\n'.join(lines))

        file_size = os.path.getsize(self.dump_path) / 1024 / 1024
        print(f"✅ 已导出: {self.dump_path} ({file_size:.1f} MB)")
        print(f"   导入:   cat {os.path.basename(self.dump_path)} | cypher-shell -u neo4j -p bencao123")

    def close(self):
        if self.driver:
            self.driver.close()


def main():
    parser = argparse.ArgumentParser(description='《本草纲目》知识图谱构建')
    parser.add_argument('--dry-run', action='store_true',
                        help='预览图谱结构，不导入 Neo4j')
    parser.add_argument('--dump', type=str, default=None,
                        help='导出为 Cypher 脚本文件 (如: --dump kg.cypher)')
    parser.add_argument('--input', type=str, default=None,
                        help='标注数据路径 (默认: prelabeled_labelstudio.json)')
    parser.add_argument('--struct', type=str, default=None,
                        help='结构化数据路径 (默认: 本草纲目.json)')
    parser.add_argument('--password', type=str, default=None,
                        help=f'Neo4j 密码 (默认: {NEO4J_PASSWORD})')
    parser.add_argument('--quality-policy', choices=('mark', 'drop'), default='mark',
                        help='可疑跨度处理策略: mark=保留并标 needs_review (默认), drop=丢弃单字实体')
    args = parser.parse_args()

    password = args.password or NEO4J_PASSWORD

    struct_path = args.struct or os.path.join(BASE, '本草纲目.json')
    annotation_path = args.input or resolve_annotation_path(BASE)

    # 验证文件存在
    if not os.path.exists(struct_path):
        print(f"❌ 结构化数据不存在: {struct_path}")
        return
    if not os.path.exists(annotation_path):
        print(f"❌ 标注数据不存在: {annotation_path}")
        return

    print("=" * 60)
    print("  《本草纲目》知识图谱构建工具")
    print("=" * 60)

    if args.dry_run:
        print("  ⚠ DRY RUN 模式 — 预览不导入")
    if args.dump:
        print(f"   导出模式 — 输出: {args.dump}")

    try:
        builder = KnowledgeGraphBuilder(dry_run=args.dry_run, dump_path=args.dump,
                                        password=password, quality_policy=args.quality_policy)

        # Step 1: 加载结构化数据
        builder.load_structured_data(struct_path)

        # Step 2: 加载标注数据
        builder.load_annotations(annotation_path)

        # Step 3: 构建图谱
        builder.build_graph()

        # Step 3.5: 加载结构化中医知识扩展
        supplemental_dir = os.path.join(BASE, '新建文件夹')
        if os.path.isdir(supplemental_dir):
            builder.load_supplemental_data(supplemental_dir)

        # Step 4: 导入 Neo4j
        builder.import_to_neo4j(batch_size=2000)

    except Exception as e:
        print(f"\n❌ 错误: {e}")
        import traceback
        traceback.print_exc()
    finally:
        if 'builder' in locals():
            builder.close()


if __name__ == '__main__':
    main()
