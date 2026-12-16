import json
from pathlib import Path

def test_root_cause_taxonomy_and_split_are_valid():
    tax = json.loads(Path('eval/root_cause_taxonomy.json').read_text(encoding='utf-8'))
    split = json.loads(Path('eval/root_cause_split.json').read_text(encoding='utf-8'))
    valid_classes = {c['id'] for c in tax['classes']}
    valid_sw = set(tax['supported_software'].keys())
    assert 'unknown' in valid_classes and len(valid_classes) == 8
    assert valid_sw == {'demo_app', 'postgresql', 'mysql'}
    dev_ids = [r['slot_id'] for r in split['dev']]
    test_ids = [r['slot_id'] for r in split['test']]
    assert len(dev_ids) == 12 and len(test_ids) == 18
    assert set(dev_ids).isdisjoint(set(test_ids))
    for row in split['dev'] + split['test']:
        assert row['cause_class'] in valid_classes
        assert row['software'] in valid_sw
