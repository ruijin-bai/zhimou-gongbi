"""Check the local delivery manifest; never connect to a database or provider."""
import hashlib
import json
from pathlib import Path


def main() -> None:
    root = Path(__file__).resolve().parents[2]
    status = json.loads((root / 'docs/competition-upgrade/STATUS.json').read_text(encoding='utf-8'))
    evidence = status['evidence']
    current = (root / 'docs/CURRENT.md').read_text(encoding='utf-8')
    for row in evidence.values():
        target = (root / row['path']).resolve()
        if not target.is_relative_to(root) or not target.is_file():
            raise ValueError(f"Missing or out-of-workspace evidence: {row['path']}")
        if hashlib.sha256(target.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError(f"Evidence changed since the checkpoint: {row['path']}")
        if row['kind'] == 'native':
            result = json.loads(target.read_text(encoding='utf-8-sig'))
            checks = result.get('results')
            if not checks or any(check.get('passed') is not True for check in checks):
                raise ValueError(f"Native checks not passed: {row['path']}")
            if result.get('pageErrors'):
                raise ValueError(f"Native page errors: {row['path']}")
        elif row['kind'] == 'native_aggregate':
            result = json.loads(target.read_text(encoding='utf-8-sig'))
            if type(result.get('passed')) is not int or result['passed'] != row['passed_cases'] or result['passed'] != 1:
                raise ValueError(f"Aggregate native count disagrees: {row['path']}")
            if result.get('business_database_modified') is not False:
                raise ValueError(f"Aggregate native business scope unclear: {row['path']}")
    acceptance = status['acceptance']
    expected = {f'A{i:02d}' for i in range(22)}
    if set(acceptance) != expected:
        raise ValueError('A00-A21 coverage incomplete')
    for code, row in acceptance.items():
        if row['state'] not in ('passed_local_software', 'passed_real_validation', 'conditions_insufficient', 'implementation_pending', 'deferred_out_of_scope'):
            raise ValueError(f'Invalid acceptance state: {code}')
        if not row['result'] or any(ref not in evidence for ref in row['evidence']):
            raise ValueError(f'Missing acceptance evidence: {code}')
        if code not in current:
            raise ValueError(f'CURRENT omits acceptance: {code}')
    requirements = status['requirements']
    if set(requirements) != {f'R{i:02d}' for i in range(1, 12)}:
        raise ValueError('R01-R11 coverage incomplete')
    for code, row in requirements.items():
        if code not in current or any(ref not in acceptance for ref in row['acceptance']):
            raise ValueError(f'Invalid requirement coverage: {code}')
    for archive in status['previous_state_archives']:
        original = root / archive['path']
        if hashlib.sha256(original.read_bytes()).hexdigest() != archive['sha256']:
            raise ValueError('Previous state archive changed')
    counts = status['final_broad_checks']['backend']
    regression = (root / evidence[counts.get('evidence', 'E00')]['path']).read_text(encoding='utf-8-sig')
    expected_summary = ', '.join(f"{counts[key]} {word}" for key, word in
                                 [('passed', 'passed'), ('skipped', 'skipped'),
                                  ('deselected', 'deselected'), ('warnings', 'warnings')])
    if expected_summary not in regression:
        raise ValueError('Final backend counts disagree with evidence')
    if status['gates']['G1'].get('business_calendar_supplement') == 'verified':
        history = status['historical_import']
        trial = json.loads((root / evidence[history['current_source_trial_evidence']]['path']).read_text(encoding='utf-8'))
        if not trial.get('passed') or trial.get('business_database_modified') is not False:
            raise ValueError('Current business-week source trial not passed or not isolated')
        for key, expected_value in {'source_sha256': history['current_source_preview_sha256'],
            'opening_date': '2026-10-01', 'source_label_date': '2026-10-02', 'next_week': ['2026-10-02', '2026-10-08'],
            'opening_total': history['opening_total'], 'annual_total': history['annual_2026'],
            'oct01_excluded': True, 'oct02_increment': '100.00', 'corrected_increment': '80.00',
            'cross_month_week_not_apportioned': True, 'source_read_only': True}.items():
            if trial.get(key) != expected_value:
                raise ValueError(f'Business calendar receipt mismatch: {key}')
        native = json.loads((root / evidence[history['business_calendar_native_evidence']]['path']).read_text(encoding='utf-8'))
        if not native.get('results') or any(row.get('passed') is not True for row in native['results']):
            raise ValueError('Business calendar native checks not passed')
        if not any(row.get('source_sha256') == history['current_source_preview_sha256'] for row in native['results']):
            raise ValueError('Native history did not exercise the currently reconciled source')
    evaluation = json.loads((root / evidence['E32']['path']).read_text(encoding='utf-8'))
    roles = json.loads((root / evidence['E33']['path']).read_text(encoding='utf-8'))
    if not roles['raw_observations'] and acceptance['A14']['state'] != 'conditions_insufficient':
        raise ValueError('Real role acceptance must remain incomplete without observations')
    if evaluation['selected_cases'] == 0:
        if acceptance['A15']['state'] != 'conditions_insufficient':
            raise ValueError('Real model acceptance must remain incomplete without labels')
        if status['gates']['G2']['real_acceptance'] != 'conditions_insufficient':
            raise ValueError('G2 cannot be declared accepted from synthetic protocol checks')
    print(json.dumps({'state': 'passed', 'evidence_files': len(evidence), 'requirements': 11,
                      'acceptance_cases': 22, 'database_connections': 0, 'model_calls': 0,
                      'real_G2_accepted': status['gates']['G2']['real_acceptance'] == 'passed_real_validation',
                      'scope': 'local manifest integrity, not independent business acceptance'},
                     ensure_ascii=True))


if __name__ == '__main__':
    main()
