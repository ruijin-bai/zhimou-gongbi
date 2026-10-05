import { useEffect,useRef,useState } from 'react'
import { Alert,Box,Button,Checkbox,FormControlLabel,Paper,Stack,TextField,Typography } from '@mui/material'
import { useProject } from '../../store/ProjectContext'
import { useAuth } from '../../hooks/useAuth'
import { useUIContext } from '../../store/UIContext'
import { aiRunApi,type AIBudget } from '../../api/aiRuns'

export default function AIBudgetPanel() {
  const {currentProject}=useProject();const {token,user}=useAuth();const {setUnsavedChanges}=useUIContext()
  const [value,setValue]=useState<AIBudget|null>(null),[error,setError]=useState(''),[busy,setBusy]=useState(false),[dirty,setDirty]=useState(false)
  const serial=useRef(0)
  const allowed=['admin','manager','project_manager'].includes(user?.role||'')
  useEffect(()=>{
    const request=++serial.current;setValue(null);setDirty(false);setError('')
    if(currentProject&&token&&allowed) aiRunApi.budget(token,currentProject.id).then(result=>{if(request===serial.current)setValue(result)})
      .catch(err=>{if(request===serial.current)setError(err instanceof Error?err.message:'AI预算读取失败')})
    return()=>{serial.current++}
  },[currentProject?.id,token,allowed])
  useEffect(()=>{setUnsavedChanges(dirty);return()=>setUnsavedChanges(false)},[dirty,setUnsavedChanges])
  const save=async()=>{
    if(!value||!token||!currentProject||busy)return
    const request=serial.current;setBusy(true);setError('')
    try{
      const result=await aiRunApi.updateBudget(token,currentProject.id,{expected_version:value.version,enabled:value.enabled,
        daily_calls:value.daily_calls,daily_reserved_tokens:value.daily_reserved_tokens})
      if(request===serial.current){setValue(result);setDirty(false)}
    }catch(err){if(request===serial.current)setError(err instanceof Error?err.message:'AI预算保存失败')}
    finally{if(request===serial.current)setBusy(false)}
  }
  if(!allowed)return <Alert severity="info">当前岗位没有AI预算配置权限</Alert>
  if(!currentProject)return <Alert severity="info">请先选择项目</Alert>
  return <Paper variant="outlined" sx={{p:2}}>
    <Typography variant="h6">项目AI日额度</Typography>
    {error&&<Alert severity="warning" sx={{my:1}}>{error}</Alert>}
    {value?<Stack spacing={2} sx={{mt:2}}>
      <Typography variant="body2">{value.day} · {value.timezone} · 调用或预留 {value.used_calls_or_reservations} · token预留 {value.reserved_tokens}</Typography>
      <Typography variant="body2">有供应商实际用量时按实际计算；缺失时保守预留，不代表已计费。供应商单价未核实，不换算费用。</Typography>
      <FormControlLabel control={<Checkbox checked={value.enabled} disabled={busy} onChange={event=>{setValue({...value,enabled:event.target.checked});setDirty(true)}}/>} label="允许新的AI请求"/>
      <Box sx={{display:'flex',gap:2,flexWrap:'wrap'}}>{([
        ['daily_calls','每日调用上限',10000],['daily_reserved_tokens','每日token预留上限',10000000],
      ] as const).map(([key,label,max])=><TextField key={key} label={label} type="number" value={value[key]} disabled={busy}
        inputProps={{min:0,max,step:1}} onChange={event=>{const next=Number(event.target.value);if(Number.isInteger(next)&&next>=0&&next<=max){setValue({...value,[key]:next});setDirty(true)}}}/>)}</Box>
      <Typography variant="body2">单用户同时1个、项目同时2个请求。额度耗尽或AI不可用时，人工填报和现有复核继续可用。</Typography>
      <Button variant="contained" disabled={busy||!dirty} onClick={()=>void save()}>保存AI额度</Button>
    </Stack>:<Typography sx={{mt:2}}>正在读取AI额度…</Typography>}
  </Paper>
}
