"""Explicit management mapping of source labels; original cells/grain remain immutable."""
from copy import deepcopy
from datetime import date, timedelta
from decimal import Decimal
from app.core.exceptions import ValidationException
from app.services.value_workbook_parser import money


def business_history_view(sheet, mapping):
    """A source week label on/after settlement refers to the preceding settlement day.

    Month/year bounds are never adjusted or split. This opt-in policy is recorded in
    the batch, and both source and business dates are frozen on every affected row.
    """
    result = deepcopy(sheet)
    weekday = mapping.get('business_week_end_weekday')
    previous_end = None
    previous_cumulative = None
    prior_total = Decimal(0)
    prior_complete = True
    previous_source = None
    policy = {'version': 'source-label-preceding-settlement-v1', 'end_weekday': weekday,
        'note': mapping.get('business_calendar_note')}
    cutoff_lookup = {}
    for period in result['periods']:
        original = deepcopy(period)
        source_start, source_end = date.fromisoformat(period['period_start']), date.fromisoformat(period['period_end'])
        start, end = source_start, source_end
        if weekday is not None and period['granularity'] == 'week':
            end = source_end - timedelta(days=(source_end.weekday() - weekday) % 7)
            start = previous_end + timedelta(days=1) if previous_end else max(source_start, end - timedelta(days=6))
        if start > end or previous_end is not None and start <= previous_end:
            raise ValidationException('业务周界转换产生重叠或空期间，须核对原表日期标签')
        if weekday is not None:
            period.update(original_period=original, period_start=start.isoformat(), period_end=end.isoformat(),
                original_period_start=source_start.isoformat(), original_period_end=source_end.isoformat(), business_calendar=policy)
        cutoff_lookup[source_end.isoformat()] = end.isoformat()
        raw = period.get('raw_amount')
        cumulative = period.get('raw_cumulative_amount')
        # A whole source period's cumulative difference is computable; a daily allocation is not.
        if mapping.get('mismatch_resolution') == 'use_source_cumulative' and weekday is not None:
            baseline = previous_cumulative if previous_cumulative is not None else prior_total if prior_complete else None
            if cumulative is not None and baseline is not None:
                selected = Decimal(cumulative) - baseline
                period['selected_report_amount'] = money(selected)
                period['selected_report_raw_amount'] = str(selected)
                period['selected_report_basis'] = 'source_cumulative_difference'
                period['previous_cumulative_raw_amount'] = str(baseline)
                period['previous_cumulative_source'] = previous_source
            elif raw is not None and not period.get('cumulative_vs_period_cent_delta'):
                period['selected_report_amount'] = money(Decimal(raw))
                period['selected_report_basis'] = 'original_period_amount'
        if cumulative is not None:
            previous_cumulative = Decimal(cumulative)
        elif raw is not None and previous_cumulative is not None:
            previous_cumulative += Decimal(raw)
        else:
            previous_cumulative = None
        if cumulative is not None:
            prior_total = Decimal(cumulative)
            prior_complete = True
        elif raw is None:
            prior_complete = False
        else:
            prior_total += Decimal(raw)
        previous_end = end
        previous_source = original
    opening = result['opening_preview']
    source_cutoff = opening['cutoff_date']
    if weekday is not None:
        opening.update(original_cutoff_date=source_cutoff, cutoff_date=cutoff_lookup.get(source_cutoff), business_calendar=policy)
    cutoff = date.fromisoformat(opening['cutoff_date']) if opening['cutoff_date'] else None
    for year in mapping.get('confirmed_zero_production_years', []):
        if cutoff is None or year > cutoff.year:
            raise ValidationException('无生产年度确认不能晚于期初截点')
        for period in result['periods']:
            start, end = date.fromisoformat(period['period_start']), date.fromisoformat(period['period_end'])
            if start.year <= year <= end.year and (period.get('raw_amount') is None or Decimal(period['raw_amount']) != 0):
                raise ValidationException('年度无生产确认与原表金额或跨年未分解期间冲突，不能覆盖来源')
    return result
