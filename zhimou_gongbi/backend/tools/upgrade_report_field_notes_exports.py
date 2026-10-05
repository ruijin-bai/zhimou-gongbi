"""Read owned native receipts; reconcile all packaged hashes and frozen field-note Excel rows."""
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import zipfile

from openpyxl import load_workbook
from pypdf import PdfReader

root = Path(__file__).resolve().parents[3]
directory = Path(sys.argv[1]).resolve()
assert directory.is_relative_to(root / 'output/playwright/upgrade-report-field-notes-real')
poppler = Path('C:/Users/baiRuijin/.cache/codex-runtimes/codex-primary-runtime/dependencies/native/poppler/Library/bin/pdftoppm.exe')
results = []
for source in sorted(directory.glob('*.zip')):
    report = json.loads(source.with_suffix('.json').read_text(encoding='utf-8'))
    with zipfile.ZipFile(source) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        ledger = json.loads(archive.read('ledger.json'))
        assert ledger == report['ledger_snapshot']
        assert manifest['facts_integrity']['verdict'] == 'intact'
        packaged = [row for row in manifest['file_mapping'] if row['packaged']]
        for row in packaged:
            assert hashlib.sha256(archive.read(row['archive_path'])).hexdigest() == row['sha256']
        excel = archive.read('report.xlsx')
        wb = load_workbook(io.BytesIO(excel))
        sheet = wb['现场文字与线索']
        groups = ('activity_notes','pending_text_clues','registered_text_clues','not_registered_text_clues',
                  'pending_image_clues','registered_image_clues','not_registered_image_clues')
        notes = ledger['field_notes']
        expected = sum(len(notes[group]) for group in groups)
        assert sheet.max_row == expected + 2
        for group in groups:
            for note in notes[group]:
                assert any(row[2].value == note['text'] and row[4].value == (note.get('record_id') or note.get('run_id')) for row in list(sheet)[2:])
        pdf = archive.read('report.pdf')
        pages = PdfReader(io.BytesIO(pdf)).pages
        text = '\n'.join(page.extract_text() for page in pages)
        context=ledger['value_report'].get('report_context')
        if context:
            assert wb['产值主报']['B2'].value==context['project_name']
            assert context['project_name'] in text and context['timezone'] in text and context['template_version'] in text
        assert '现场文字与待核线索' in text and '未知' in text
        for amount in ledger['value_report']['cumulative']['amounts']:
            if amount['amount'] is not None:
                assert format(__import__('decimal').Decimal(amount['amount']), ',f') in text
        source.with_suffix('.xlsx').write_bytes(excel)
        source.with_suffix('.pdf').write_bytes(pdf)
        subprocess.run([str(poppler), '-png', '-r', '110', str(source.with_suffix('.pdf')), str(source.with_suffix(''))], check=True)
        results.append({'report_id': report['id'], 'notes': expected, 'source_hashes_verified': len(packaged),
            'pdf_pages': len(pages), 'same_frozen_snapshot': True, 'facts_integrity': 'intact'})
assert len(results) == 2
(directory / 'exports-verified.json').write_text(json.dumps({'results': results, 'business_database_modified': False}, indent=2), encoding='utf-8')
print(json.dumps({'directory': str(directory), 'results': results}, ensure_ascii=True))
