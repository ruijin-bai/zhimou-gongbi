"""Original formula caches and source grain are retained; test inputs are synthetic workbooks."""
import io
import zipfile
from datetime import datetime
from xml.etree import ElementTree as ET
from openpyxl import Workbook
import pytest
from app.core.exceptions import ValidationException
from app.services.value_workbook_parser import ValueWorkbookParser, money
from decimal import Decimal

NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def workbook(*, annual=True, mismatch=False, empty_cache=False, missing_cache=False, weekly_qty=10):
    book = Workbook(); sheet = book.active; sheet.title = "LOT-A"
    sheet['A1'] = 'Isolated original history'
    for column, label in enumerate(['ITEM', 'DESCRIPTION', 'UNIT', 'QUANTITY', 'RATE($)', 'AMOUNT($)'], 1):
        sheet.cell(4, column, label)
    sheet['G3'] = '至2025年底剩余'; sheet['G4'] = '工程数量'; sheet['H4'] = '产值'; sheet['G5'] = 900; sheet['H5'] = 9000
    col = 9
    if annual:
        sheet.cell(3, col, '2025年已完成'); sheet.cell(4, col, '工程数量'); sheet.cell(4, col + 1, '产值')
        sheet.cell(5, col, 80); sheet.cell(5, col + 1, 800); col += 2
    for month in range(1, 7):
        sheet.cell(3, col, f'2026年{month}月已完成'); sheet.cell(4, col, '工程数量'); sheet.cell(4, col + 1, '产值')
        sheet.cell(5, col, 0 if month < 6 else 20); sheet.cell(5, col + 1, 0 if month < 6 else 200)
        sheet.cell(7, col + 1, 0 if month < 6 else 200); col += 2
    for i, end in enumerate([datetime(2026, 7, 2), datetime(2026, 7, 10)]):
        sheet.cell(3, col, end)
        for j, header in enumerate(['本周工程量', '本周产值', '开累工程量', '开累产值']): sheet.cell(4, col + j, header)
        start = (100 if annual else 20)
        qty = 110 if mismatch and i else weekly_qty
        for j, value in enumerate([qty, qty * 10, start + weekly_qty * (i + 1), (start + weekly_qty * (i + 1)) * 10]): sheet.cell(5, col + j, value)
        sheet.cell(7, col + 1, qty * 10); sheet.cell(7, col + 3, (start + weekly_qty * (i + 1)) * 10)
        col += 4
    sheet['A5'] = 'B1'; sheet['B5'] = 'Isolated fill'; sheet['C5'] = 'm3'; sheet['D5'] = 1000; sheet['E5'] = 10
    sheet['A6'] = 'B2'; sheet['B6'] = 'No measured history'; sheet['C6'] = 'm'; sheet['D6'] = 0; sheet['E6'] = 0
    sheet['A7'] = '汇总'
    if empty_cache or missing_cache: sheet['J6'] = '=IF(I6="","",I6*E6)'
    output = io.BytesIO(); book.save(output)
    if not empty_cache: return output.getvalue()
    rewritten = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(output.getvalue())) as source, zipfile.ZipFile(rewritten, 'w') as target:
        for info in source.infolist():
            content = source.read(info.filename)
            if info.filename == 'xl/worksheets/sheet1.xml':
                root = ET.fromstring(content)
                cell = next(c for c in root.iter(NS + 'c') if c.attrib['r'] == 'J6')
                cell.attrib['t'] = 'str'; content = ET.tostring(root)
            target.writestr(info, content)
    return rewritten.getvalue()


def test_granularity_remaining_unknown_and_no_fabricated_daily_or_approval():
    content = workbook()
    result = ValueWorkbookParser.preview(content)
    sheet = result['sheets'][0]
    assert [p['granularity'] for p in sheet['periods']] == ['year', *(['month'] * 6), 'week', 'week']
    assert sheet['periods'][-1]['period_start'] == '2026-07-03' and sheet['periods'][-1]['period_end'] == '2026-07-10'
    assert sheet['periods'][-2]['period_start'] == '2026-07-01'  # first source week is short
    opening = sheet['opening_preview']
    assert opening['amount'] == '1200.00' and opening['known_quantity_items'] == 1
    assert opening['quantity_items'][0]['quantity'] == '120'
    assert opening['daily_logs_created'] == opening['historical_approvals_created'] == 0
    assert sheet['periods'][0]['amount'] == '800.00' and sheet['periods'][0]['amount_basis'] == 'source_item_amounts_sum'
    assert all(p['summary_vs_detail_cent_delta'] in (None, '0.00') for p in sheet['periods'])
    assert sheet['currency'] is None and sheet['gaps'] == [{'code': 'currency_confirmation_required', 'source_label': 'RATE($)'}]
    assert sheet['items'][1]['periods'] == []  # no quantity inferred from zero contract or absent cells
    assert result['business_database_modified'] is False
    assert money(Decimal('-.0000001')) == '0.00'


def test_different_lot_layout_detected_without_assuming_2025_or_same_columns():
    first = ValueWorkbookParser.preview(workbook())['sheets'][0]
    second = ValueWorkbookParser.preview(workbook(annual=False))['sheets'][0]
    assert first['periods'][1]['quantity_column'] == 11 and second['periods'][0]['quantity_column'] == 9
    assert second['periods'][0]['period_start'] == '2026-01-01' and all(p['granularity'] != 'year' for p in second['periods'])
    assert second['opening_preview']['amount'] == '400.00'


def test_cumulative_conflict_retains_both_values_and_exact_cells():
    sheet = ValueWorkbookParser.preview(workbook(mismatch=True))['sheets'][0]
    assert sheet['periods'][-1]['amount'] == '1100.00' and sheet['opening_preview']['amount'] == '1200.00'
    assert sheet['periods'][-1]['cumulative_vs_period_cent_delta'] == '-1000.00'
    assert any(g['code'] == 'cumulative_period_mismatch' for g in sheet['gaps'])
    difference = sheet['row_reconciliation_differences'][0]
    assert difference['boq_code'] == 'B1' and Decimal(difference['quantity_delta']) == -100
    assert difference['weekly_quantity_source']['cell'] != difference['cumulative_quantity_source']['cell']


def test_cached_excel_blank_is_not_missing_cache_and_missing_cache_is_not_zero():
    blank = ValueWorkbookParser.preview(workbook(empty_cache=True))['sheets'][0]
    missing = ValueWorkbookParser.preview(workbook(missing_cache=True))['sheets'][0]
    assert not any(g['code'] == 'formula_cache_missing' for g in blank['gaps'])
    assert any(g['code'] == 'formula_cache_missing' and g['cell'] == 'J6' for g in missing['gaps'])
    assert missing['items'][1]['periods'] == []


def test_non_workbook_unknown_layout_and_macro_rejected():
    for content in (b'not xlsx', b''):
        with pytest.raises(ValidationException): ValueWorkbookParser.preview(content)
    book = Workbook(); output = io.BytesIO(); book.save(output)
    with pytest.raises(ValidationException, match='没有可识别'): ValueWorkbookParser.preview(output.getvalue())
    bad = io.BytesIO()
    with zipfile.ZipFile(bad, 'w') as package: package.writestr('xl/vbaProject.bin', b'unused')
    with pytest.raises(ValidationException, match='无宏'): ValueWorkbookParser.preview(bad.getvalue())
