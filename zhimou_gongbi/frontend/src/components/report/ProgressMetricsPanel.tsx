/** ProgressMetricsPanel — 报表核心指标条
 *
 * 管理价值全在「参照系」里：只给「完成度 42%」「工程量 156 m³」这种孤零零的绝对值，
 * 读者无法判断本周干得好不好。所以这里强制呈现三组对比：
 *   形象进度：期初 → 期末（本期推进 N pt）
 *   工程量：  本期 X / 累计 Y / 占合同量 Z%
 *   产值：    原件数值 / 累计值 / 占合同额 Z%；原件未提供币种时明确标注。
 * 期初缺记录时显示「无法计算」而不是拿 0 冒充。
 */
import React from 'react'
import { Box, Card, CardContent, Typography } from '@mui/material'

interface Props {
  periodLabel: string
  completionPercent?: number | null
  completionPercentStart?: number | null
  progressDelta?: number | null
  totalQuantity?: number | null
  quantityUnit?: string | null
  cumulativeQuantity?: number | null
  contractQuantity?: number | null
  totalOutputValue?: number | null
  cumulativeOutputValue?: number | null
  contractValue?: number | null
  /** 项目级汇总不展示「占合同量/占合同额」：多单位不可加、合同额口径常不完整 */
  showContractRatio?: boolean
}

const C_OK = '#2E7D32'
const C_WARN = '#E07B39'
const C_BAD = '#C62828'

const num = (v: number | null | undefined, digits = 0) =>
  v === null || v === undefined
    ? '—'
    : Number(v).toLocaleString('zh-CN', { minimumFractionDigits: 0, maximumFractionDigits: digits })

const pct = (part: number | null | undefined, whole: number | null | undefined) => {
  if (part == null || whole == null || whole === 0) return null
  return (Number(part) / Number(whole)) * 100
}

const Metric: React.FC<{ label: string; children: React.ReactNode }> = ({ label, children }) => (
  <Box sx={{ minWidth: 168 }}>
    <Typography variant="caption" sx={{ color: '#5A6675', display: 'block', mb: 0.25 }}>
      {label}
    </Typography>
    {children}
  </Box>
)

const ProgressMetricsPanel: React.FC<Props> = ({
  periodLabel,
  completionPercent,
  completionPercentStart,
  progressDelta,
  totalQuantity,
  quantityUnit,
  cumulativeQuantity,
  contractQuantity,
  totalOutputValue,
  cumulativeOutputValue,
  contractValue,
  showContractRatio = true,
}) => {
  // 缺失金额保留“未知”；零是已知值。
  const deltaColor = progressDelta == null ? '#5A6675' : progressDelta > 0 ? C_OK : progressDelta < 0 ? C_BAD : C_WARN
  const qtyRate = showContractRatio ? pct(cumulativeQuantity, contractQuantity) : null
  const valueRate = showContractRatio ? pct(cumulativeOutputValue, contractValue) : null
  const unit = quantityUnit || ''

  return (
    <Card sx={{ bgcolor: '#FFFFFF', mb: 2, border: '1px solid #E3E8EF' }}>
      <CardContent>
        <Typography variant="subtitle1" sx={{ color: '#1F2933', fontWeight: 600, mb: 1.5 }}>
          核心指标
        </Typography>
        <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
          <Metric label={`形象进度（${periodLabel}推进量）`}>
            {completionPercent == null ? (
              <Typography variant="body1" sx={{ color: '#5A6675' }}>—</Typography>
            ) : (
              <>
                <Typography variant="h6" sx={{ color: '#1F2933', fontWeight: 600, lineHeight: 1.2 }}>
                  {completionPercentStart != null ? `${completionPercentStart}% → ` : ''}
                  {completionPercent}%
                </Typography>
                <Typography variant="caption" sx={{ color: deltaColor, fontWeight: 600 }}>
                  {progressDelta == null
                    ? '期初无日报记录，无法计算推进量'
                    : `${periodLabel} ${progressDelta > 0 ? '+' : ''}${progressDelta} pt`}
                </Typography>
              </>
            )}
          </Metric>

          <Metric label={`工程量（本期 / 累计 / 占合同量）`}>
            <Typography variant="h6" sx={{ color: '#1F2933', fontWeight: 600, lineHeight: 1.2 }}>
              {totalQuantity == null ? '—' : `${num(totalQuantity, 2)} ${unit}`.trim()}
            </Typography>
            <Typography variant="caption" sx={{ color: '#5A6675' }}>
              {cumulativeQuantity == null
                ? '累计无数据'
                : `累计 ${num(cumulativeQuantity, 2)} ${unit}`.trim()}
              {qtyRate != null ? ` · 占合同量 ${qtyRate.toFixed(1)}%` : ''}
            </Typography>
          </Metric>

          <Metric label="产值（本期 / 累计 / 占合同额）">
            <Typography variant="h6" sx={{ color: '#1565A0', fontWeight: 600, lineHeight: 1.2 }}>
              {totalOutputValue == null ? '未知' : `${num(totalOutputValue, 2)}（原记录未提供币种）`}
            </Typography>
            <Typography variant="caption" sx={{ color: '#5A6675' }}>
              {cumulativeOutputValue == null ? '累计未知' : `累计 ${num(cumulativeOutputValue, 2)}（币种未提供）`}
              {valueRate != null ? ` · 占合同额 ${valueRate.toFixed(1)}%` : ''}
            </Typography>
          </Metric>
        </Box>
      </CardContent>
    </Card>
  )
}

export default ProgressMetricsPanel
