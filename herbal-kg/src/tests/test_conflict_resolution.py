import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from finalize_conflict_review import choose_main_value
from train_ner_full import resolve_bio_path
from build_kg import KnowledgeGraphBuilder
from apply_property_review_corrections import (
    reconcile_property_corrections,
    repair_truncated_toxicity_spans,
)


def test_resolve_bio_path_prefers_corrected_gold_standard(tmp_path):
    corrected = tmp_path / 'corrected_bio.json'
    corrected.write_text('[]', encoding='utf-8')
    (tmp_path / 'labeled_bio.json').write_text('[]', encoding='utf-8')

    assert resolve_bio_path(tmp_path) == str(corrected)


def test_choose_main_value_keeps_both_toxic_and_non_toxic_values():
    values = ["苦，寒，无毒", "辛，温，有小毒"]
    result = choose_main_value(values)
    assert "无毒" in result
    assert "有小毒" in result
    assert "出处" in result
    assert result.count("；") >= 1


def test_choose_main_value_keeps_longest_for_non_toxic_variants():
    values = ["甘，平，无毒", "甘，寒，无毒"]
    result = choose_main_value(values)
    assert result == "甘，平，无毒（出处：本草纲目原文“气味”条）" or result == "甘，平，无毒"


def test_knowledge_graph_builder_accepts_corrected_bio_gold_data(tmp_path):
    gold_path = tmp_path / 'corrected_bio.json'
    gold_path.write_text(json.dumps([
        {
            'chars': list('甘草温平'),
            'labels': ['B-HERB', 'I-HERB', 'B-PROPERTY', 'I-PROPERTY'],
            'meta': {'name': '甘草', 'category': '草部', 'section': '气味'}
        }
    ]), encoding='utf-8')

    builder = KnowledgeGraphBuilder(dry_run=True)
    loaded = builder.load_annotations(str(gold_path))

    assert loaded == 1
    assert '甘草' in builder.herbs or builder.entities
    assert builder.entities['甘草']['PROPERTY']['温平'] > 0


def test_cypher_dump_uses_endpoint_labels_and_preserves_properties(tmp_path):
    output_path = tmp_path / 'graph.cypher'
    builder = KnowledgeGraphBuilder(dry_run=True, dump_path=str(output_path))
    builder.nodes = {
        'Herb': {'同名实体': {'category': '草部'}},
        'Property': {'同名实体': {'frequency': 2}},
    }
    builder.relations = [('同名实体', 'HAS_PROPERTY', '同名实体', {'source': "李时珍's本草"})]

    builder._dump_cypher()
    script = output_path.read_text(encoding='utf-8')

    assert script.index('CREATE INDEX IF NOT EXISTS FOR (n:Herb)') < script.index('MERGE (n:Herb')
    assert "MERGE (n:Herb {name: '同名实体'}) SET n += {category: '草部'}" in script
    assert "MATCH (a:Herb {name: '同名实体'}), (b:Property {name: '同名实体'})" in script
    assert "source: '李时珍\\'s本草'" in script


def test_cypher_dump_cleans_stale_property_edges_and_orphans(tmp_path):
    output_path = tmp_path / 'graph.cypher'
    builder = KnowledgeGraphBuilder(dry_run=True, dump_path=str(output_path))
    builder.herbs = {'甘草': {}, '人参': {}}
    builder.nodes = {'Herb': {'甘草': {}, '人参': {}}, 'Property': {'有小毒': {}}}
    builder.relations = [('甘草', 'HAS_PROPERTY', '有小毒', {})]

    builder._dump_cypher()
    script = output_path.read_text(encoding='utf-8')

    clear_old = script.index("UNWIND ['人参', '甘草'] AS herb_name")
    recreate = script.index('MERGE (a)-[r:HAS_PROPERTY]->(b)')
    clear_orphans = script.index('MATCH (p:Property) WHERE NOT (p)--() DELETE p;')
    assert clear_old < recreate < clear_orphans


def test_indexes_cover_all_graph_node_labels():
    builder = KnowledgeGraphBuilder(dry_run=True)
    builder.nodes = {'Herb': {}, 'Origin': {}, 'Property': {}}
    statements = []
    builder._run_cypher = lambda cypher, params=None: statements.append(cypher)

    builder._create_indexes()

    assert any('(n:Origin)' in statement for statement in statements)
    assert all(any(f'(n:{label})' in statement for statement in statements)
               for label in ('Acupoint', 'ClassicalText', 'Drug', 'Pattern'))


def test_import_verification_fails_when_a_relationship_is_missing():
    class FakeResult:
        def __init__(self, matched):
            self.matched = matched

        def single(self):
            return {'matched': self.matched}

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def run(self, query, **params):
            if 'names' in params:
                return FakeResult(len(params['names']))
            return FakeResult(len(params['rows']) - 1)

    class FakeDriver:
        def session(self):
            return FakeSession()

    builder = KnowledgeGraphBuilder(dry_run=True)
    builder.driver = FakeDriver()
    builder.nodes = {
        'Herb': {'甘草': {}},
        'Property': {'温平': {}},
    }
    builder.relations = [('甘草', 'HAS_PROPERTY', '温平', {})]

    with pytest.raises(RuntimeError, match='HAS_PROPERTY 关系 0/1'):
        builder._verify_import(batch_size=1)


def test_summary_uses_unique_graph_counts(capsys):
    builder = KnowledgeGraphBuilder(dry_run=True)
    builder.nodes = {
        'Herb': {'甘草': {}, '人参': {}},
        'Property': {'温平': {}},
    }
    builder.relations = [('甘草', 'HAS_PROPERTY', '温平', {})]
    builder.stats['herb_nodes'] = 99
    builder.stats['entity_nodes']['Property'] = 99
    builder.stats['relations']['HAS_PROPERTY'] = 99

    builder._print_summary()

    output = capsys.readouterr().out
    assert '节点总数:  3' in output
    assert '关系总数:  1' in output
    assert 'Herb (药物)' in output
    assert 'Property' in output


def test_property_review_correction_expands_truncated_toxicity_span():
    record = {
        'chars': list('有小毒。'),
        'labels': ['B-PROPERTY', 'O', 'O', 'O'],
        'meta': {'name': '赤龙浴水'},
    }

    report = reconcile_property_corrections([record], [
        {'row': 255, 'herb': '赤龙浴水', 'property': '有小毒'},
    ])

    assert len(report['applied']) == 1
    assert record['labels'] == ['B-PROPERTY', 'I-PROPERTY', 'I-PROPERTY', 'O']


def test_truncated_toxicity_repair_uses_adjacent_source_text_only():
    records = [
        {'chars': list('有小毒。'), 'labels': ['B-PROPERTY', 'O', 'O', 'O'],
         'meta': {'name': '溪狗'}},
        {'chars': list('有小毒。'), 'labels': ['B-PROPERTY', 'B-INDICATION', 'O', 'O'],
         'meta': {'name': '其他药材'}},
    ]

    repairs = repair_truncated_toxicity_spans(records)

    assert len(repairs) == 1
    assert repairs[0]['property'] == '有小毒'
    assert records[0]['labels'] == ['B-PROPERTY', 'I-PROPERTY', 'I-PROPERTY', 'O']
    assert records[1]['labels'] == ['B-PROPERTY', 'B-INDICATION', 'O', 'O']


def test_herb_search_matches_all_source_attributes_and_returns_highlights(tmp_path, monkeypatch):
    import api

    data_path = tmp_path / 'herbs.json'
    data_path.write_text(json.dumps([{
        'name': '甲药', 'category': '草部', 'source': '纲目',
        '炮制': '去皮微炒', '附方': '甲药散，用乙药同煎。',
    }], ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(api, 'HERBS_PATH', data_path)

    result = api.herbs(q='微炒', category='', limit=10)

    assert result['total'] == 1
    assert result['items'][0]['preparation'] == '去皮微炒'
    assert result['items'][0]['formulas'] == '甲药散，用乙药同煎。'


def test_herb_detail_returns_source_mention_relationships(tmp_path, monkeypatch):
    import api

    data_path = tmp_path / 'herbs.json'
    data_path.write_text(json.dumps([
        {'name': '甲药', 'category': '草部', 'source': '纲目', '附方': '甲药散，用乙药同煎。'},
        {'name': '乙药', 'category': '草部', 'source': '纲目', '气味': '甘，平。'},
        {'name': '酒', 'category': '水部', 'source': '纲目', '气味': '甘，温。'},
    ], ensure_ascii=False), encoding='utf-8')
    monkeypatch.setattr(api, 'HERBS_PATH', data_path)

    result = api.herb_detail('甲药')

    assert result['_relations'] == [{'name': '乙药', 'sections': ['附方']}]


def test_property_refresh_is_scoped_to_current_herb_names():
    class FakeCounters:
        relationships_deleted = 2

    class FakeSummary:
        counters = FakeCounters()

    class FakeResult:
        def consume(self):
            return FakeSummary()

    class FakeSession:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc_value, traceback):
            return False

        def run(self, query, **params):
            self.query = query
            self.params = params
            return FakeResult()

    class FakeDriver:
        def __init__(self):
            self.fake_session = FakeSession()

        def session(self):
            return self.fake_session

    builder = KnowledgeGraphBuilder(dry_run=True)
    builder.herbs = {'药材乙': {}, '药材甲': {}}
    builder.driver = FakeDriver()

    builder._refresh_property_relationships(batch_size=10)

    assert builder.driver.fake_session.params['names'] == ['药材乙', '药材甲']
    assert 'HAS_PROPERTY' in builder.driver.fake_session.query
    assert 'DELETE r' in builder.driver.fake_session.query
