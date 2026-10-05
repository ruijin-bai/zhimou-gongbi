/** 商务核算员推荐的清单单价 → 商务确认币种/单价后写入施工任务价格依据（留痕） */
import React, { useState } from 'react'
import { Button, Dialog, DialogActions, DialogContent, DialogTitle, Stack, TextField, Typography } from '@mui/material'
import { siteloopApi, type Suggestion } from '../../api/siteloop'

const PriceApplyButton: React.FC<{ s: Suggestion; onDone?: () => void }> = ({ s, onDone }) => {
  const a = s.proposed_action || {}
  const [open, setOpen] = useState(false)
  const [currency, setCurrency] = useState('')
  const [price, setPrice] = useState(String(a.unit_price || ''))
  const [err, setErr] = useState('')
  if (a.type !== 'apply_price') return null
  const submit = async () => {
    try { await siteloopApi.applyPrice(s.id, { currency, unit_price: price, price_basis: a.price_basis }); setOpen(false); onDone?.() } catch (e) { setErr((e as Error).message) }
  }
  return (
    <>
      <Button size="small" variant="contained" onClick={() => setOpen(true)}>确认单价</Button>
      <Dialog open={open} onClose={() => setOpen(false)} fullWidth maxWidth="xs">
        <DialogTitle>确认清单单价</DialogTitle>
        <DialogContent>
          <Typography sx={{ fontSize: 12.5, color: '#5A6675' }}>依据：{a.price_basis}。币种必须由商务确认，系统不猜测。</Typography>
          <Stack gap={1.5} sx={{ mt: 1.5 }}>
            <TextField label="单价" value={price} onChange={(e) => setPrice(e.target.value)} />
            <TextField label="币种（3位代码，如 USD/NGN）" value={currency} onChange={(e) => setCurrency(e.target.value.toUpperCase())} />
          </Stack>
          {err && <Typography color="error" sx={{ fontSize: 12.5, mt: 1 }}>{err}</Typography>}
        </DialogContent>
        <DialogActions><Button onClick={() => setOpen(false)}>取消</Button><Button variant="contained" disabled={!/^[A-Z]{3}$/.test(currency) || !price} onClick={submit}>写入任务价格依据</Button></DialogActions>
      </Dialog>
    </>
  )
}
export default PriceApplyButton
