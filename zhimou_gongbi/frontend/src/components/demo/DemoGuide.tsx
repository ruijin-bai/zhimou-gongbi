/** DemoGuide — 分步引导气泡 */
import React from 'react'
import { Popper, Paper, Typography, Button, Box, IconButton } from '@mui/material'
import CloseIcon from '@mui/icons-material/Close'
import { useDemo } from './DemoProvider'

const STEPS = [
  { title: '欢迎来到智眸·工笔', desc: '基于现场影像的施工日志及报表自动生成平台。点击下一步开始演示。' },
  { title: '影像中心', desc: '在此上传现场施工影像，系统自动提取EXIF元数据并生成缩略图。' },
  { title: '影像识别（影像中心内）', desc: '核心功能！进入影像中心后切换至「影像识别」标签，系统调用多模态大模型识别6类施工要素，无API Key时自动降级到规则引擎。' },
  { title: '日报生成', desc: '识别结果自动映射为日报草稿，技术员快速校核后一键提交复核。' },
  { title: '管理看板', desc: '实时聚合各工点日报数据，可视化展示提交率、进度趋势、投入汇总。' },
]

const DemoGuide: React.FC = () => {
  const { active, step, next, prev, stop } = useDemo()

  if (!active) return null

  const current = STEPS[step]
  const isLast = step === STEPS.length - 1

  return (
    <Popper open={active} placement="top" anchorEl={document.body} sx={{ position: 'fixed', bottom: 80, right: 24, zIndex: 9999 }}>
      <Paper sx={{ p: 3, maxWidth: 360, bgcolor: '#FFFFFF', border: '1px solid #1565A0' }}>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', mb: 1 }}>
          <Typography variant="h6" sx={{ color: '#1565A0' }}>
            {current.title}
          </Typography>
          <IconButton size="small" onClick={stop} sx={{ color: '#5A6675' }}>
            <CloseIcon fontSize="small" />
          </IconButton>
        </Box>
        <Typography variant="body2" sx={{ color: '#1F2933', mb: 2 }}>
          {current.desc}
        </Typography>
        <Box sx={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
          <Typography variant="caption" sx={{ color: '#5A6675' }}>
            {step + 1} / {STEPS.length}
          </Typography>
          <Box>
            {step > 0 && (
              <Button size="small" onClick={prev} sx={{ mr: 1, color: '#5A6675' }}>
                上一步
              </Button>
            )}
            <Button size="small" variant="contained" onClick={isLast ? stop : next}>
              {isLast ? '完成' : '下一步'}
            </Button>
          </Box>
        </Box>
      </Paper>
    </Popper>
  )
}

export default DemoGuide
