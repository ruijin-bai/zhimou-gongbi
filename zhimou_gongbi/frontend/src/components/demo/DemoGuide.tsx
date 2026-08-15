/** DemoGuide — 分步演示引导（随步骤自动跳转到对应页面） */
import React, { useEffect } from 'react'
import { Popper, Paper, Typography, Button, Box, IconButton, Chip, Fade } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import PlayArrowIcon from '@mui/icons-material/PlayArrow'
import { useNavigate } from 'react-router-dom'
import { useDemo } from './DemoProvider'
import { COLORS } from '../../utils/constants'

/** 每个步骤对应一个页面路由 + 引导文案 */
const STEPS = [
  {
    title: '欢迎来到智眸·工笔',
    desc: 'AI 让施工日志编制从 1 小时缩短到 5-15 分钟。点击「下一步」走完一遍核心流程。',
    route: '/dashboard',
    tag: '起点',
  },
  {
    title: '① 影像中心',
    desc: '手机/无人机拍摄的现场照片自动归档：按项目、工点、日期存储，自动提取 EXIF 元数据并生成缩略图。',
    route: '/images',
    tag: '上传归档',
  },
  {
    title: '② 多模态 AI 识别',
    desc: '在影像中心「AI 识别」工作台选中照片，系统调用多模态大模型抽取施工部位、工序、人员、机械、材料、完成状态、现场问题 7 类要素。',
    route: '/images',
    tag: '核心 AI 能力',
  },
  {
    title: '③ 日报草稿生成',
    desc: '识别结果一键映射为结构化日报草稿，技术员快速校核后提交复核，管理端审核通过后入库。',
    route: '/daily-logs',
    tag: '日志编制',
  },
  {
    title: '④ 周月报自动汇总',
    desc: '日报入库后自动汇总生成周报/月报，含人天、机械、工程量、产值、完成度结构化统计，一键导出 Excel / PDF。',
    route: '/reports',
    tag: '报表汇总',
  },
  {
    title: '⑤ 管理看板',
    desc: '实时聚合各工点数据：提交率、进度趋势、投入汇总、问题分布、试点量化指标（编制耗时 / AI 草稿可用率）。',
    route: '/dashboard',
    tag: '管理驾驶舱',
  },
]

const DemoGuide: React.FC = () => {
  const { active, step, next, prev, stop } = useDemo()
  const navigate = useNavigate()

  // 步骤变化时自动跳转到对应页面
  useEffect(() => {
    if (active && STEPS[step]) {
      navigate(STEPS[step].route)
    }
  }, [active, step, navigate])

  if (!active) return null

  const current = STEPS[step]
  const isLast = step === STEPS.length - 1

  return (
    <Fade in={active}>
      <Box sx={{ position: 'fixed', bottom: 24, right: 24, zIndex: 9999, width: 380, maxWidth: 'calc(100vw - 32px)' }}>
        <Paper
          elevation={8}
          sx={{
            p: 3,
            borderRadius: 3,
            border: `1px solid ${COLORS.blue}`,
            background: 'linear-gradient(135deg, #FFFFFF 0%, #F4F8FC 100%)',
          }}
        >
          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
            <Chip
              label={current.tag}
              size="small"
              sx={{ bgcolor: 'rgba(21,101,160,0.12)', color: COLORS.blue, fontWeight: 600 }}
            />
            <IconButton size="small" onClick={stop} sx={{ color: COLORS.textSecondary }}>
              <CloseIcon fontSize="small" />
            </IconButton>
          </Box>
          <Typography variant="h6" sx={{ color: COLORS.text, fontWeight: 700, mb: 1 }}>
            {current.title}
          </Typography>
          <Typography variant="body2" sx={{ color: COLORS.textSecondary, mb: 2, lineHeight: 1.7 }}>
            {current.desc}
          </Typography>

          {/* 步骤进度条 */}
          <Box sx={{ display: 'flex', gap: 0.5, mb: 2 }}>
            {STEPS.map((_, i) => (
              <Box
                key={i}
                sx={{
                  flex: 1,
                  height: 4,
                  borderRadius: 2,
                  bgcolor: i <= step ? COLORS.blue : '#DCE3EC',
                  transition: 'background-color 0.3s',
                }}
              />
            ))}
          </Box>

          <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
            <Typography variant="caption" sx={{ color: COLORS.textSecondary }}>
              {step + 1} / {STEPS.length}
            </Typography>
            <Box sx={{ display: 'flex', gap: 1 }}>
              {step > 0 && (
                <Button size="small" onClick={prev} sx={{ color: COLORS.textSecondary }}>
                  上一步
                </Button>
              )}
              {!isLast && (
                <Button size="small" onClick={stop} sx={{ color: COLORS.textSecondary }}>
                  跳过
                </Button>
              )}
              <Button
                size="small"
                variant="contained"
                endIcon={<PlayArrowIcon sx={{ fontSize: 16 }} />}
                onClick={isLast ? stop : next}
              >
                {isLast ? '完成演示' : '下一步'}
              </Button>
            </Box>
          </Box>
        </Paper>
      </Box>
    </Fade>
  )
}

export default DemoGuide
