"""Owned synthetic reference counterexamples; reuse the unchanged strict engine."""
from pathlib import Path
import copy
import hashlib
import json
import os
import sys

repo = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(repo / 'zhimou_gongbi/backend'))
from tools.eval_protocol import canonical_sha256, freeze_formal
from tools.eval_compare import compare
from tools.eval_findings import output_envelope

root = Path(os.environ['ZHIMOU_TEST_RUNTIME_ROOT']).resolve()
assert root.parent == repo / '.runtime' and root.name.startswith('mainline-pg-')
assert os.environ.get('ZHIMOU_TEST_SYNTHETIC_FIXTURES') == '1'
fixture_path = root / 'r09-fixture.json'
fixture = json.loads(fixture_path.read_text(encoding='utf-8'))
assert fixture['owned'] and fixture['synthetic'] and fixture['owned_root'] == str(root)
base = root / 'r09-inputs'
samples = json.loads((base / 'set.json').read_text(encoding='utf-8'))
results = json.loads((base / 'results.json').read_text(encoding='utf-8'))
variants = {}
for name in ['wrong-version', 'wrong-version-type', 'wrong-hash', 'missing-source', 'legacy-ambiguous']:
    case_samples, case_results = copy.deepcopy(samples), copy.deepcopy(results)
    record = next(row for row in case_results['records'] if row['sample_id'] == 'r09-case-a' and row['method_id'] == 'cross_record')
    if name == 'legacy-ambiguous':
        case_samples[0].pop('finding_labels')
        context = case_samples[0]['contexts']['cross_record']
        candidate = copy.deepcopy(context['current_evidence'][0])
        candidate['source_version'] = 2
        candidate['data']['personnel_count'] = 5
        candidate['content_sha256'] = canonical_sha256(candidate['data'])
        context['current_evidence'].append(candidate)
    else:
        for finding in record['findings']:
            ref = finding['citations'][0]
            if name == 'wrong-version': ref['source_version'] = 2
            elif name == 'wrong-version-type': ref['source_version'] = '1'
            elif name == 'wrong-hash': ref['content_sha256'] = '0' * 64
            elif name == 'missing-source': ref['source_id'] = 'r11-synthetic-unavailable-source'
    manifest = freeze_formal(case_samples)
    queue = {(row['sample_id'], row['method_id']): row for row in manifest['queue']}
    for row in case_results['records']:
        key = row['sample_id'], row['method_id']
        row['input_context_sha256'] = queue[key]['input_context_sha256']
        if row['execution']:
            row['execution']['input_context_sha256'] = queue[key]['input_context_sha256']
        if row['status'] == 'completed':
            row['execution']['output_sha256'] = canonical_sha256(output_envelope(row))
    case_results['manifest_sha256'] = manifest['manifest_sha256']
    expected = compare(case_samples, manifest, case_results)
    case = next(row for row in expected['cases'] if row['sample_id'] == 'r09-case-a' and row['method_id'] == 'cross_record')
    if name == 'legacy-ambiguous':
        assert case['findings']['status'] == 'unknown' and case['findings']['reason'] == 'labels_missing'
    else:
        assert (case['findings']['true_positive'], case['findings']['false_positive'], case['findings']['false_negative']) == (0, 2, 1)
        assert all(row['outcome'] == 'invalid_citation_or_code' for row in case['findings']['details'])
    assert len(expected['queue']) == 9 and not expected['can_claim_real_accuracy']
    directory = root / ('r11-' + name); directory.mkdir()
    files = {}
    for filename, content in [('set.json', case_samples), ('manifest.json', manifest), ('results.json', case_results), ('expected-comparison.json', expected)]:
        target = directory / filename
        with target.open('x', encoding='utf-8') as stream:
            json.dump(content, stream, ensure_ascii=False, indent=2, allow_nan=False)
        files[filename] = {'path': str(target), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest()}
    variants[name] = {'files': files, 'queue_total': 9, 'model_invocations': 0, 'synthetic': True}
fixture['reference_variants'] = variants
fixture_path.write_text(json.dumps(fixture, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print('Five owned synthetic reference variants sealed; no model or business write')
