import { useEffect, useRef, useState } from 'react'
import { MobileIcon } from './WorkbenchIcon'
interface Recognition {
 lang: string; continuous: boolean; interimResults: boolean
 start(): void; stop(): void; abort(): void
 onstart: (() => void) | null; onend: (() => void) | null
 onerror: ((event: {error: string}) => void) | null
 onresult: ((event: {results: ArrayLike<{isFinal: boolean; 0: {transcript: string}}>}) => void) | null
}
type VoiceWindow = Window & {SpeechRecognition?: new () => Recognition; webkitSpeechRecognition?: new () => Recognition}
export function VoiceInput({label = '语音补充说明', onConfirm, disabled = false, demo = false}: {label?: string; onConfirm: (text: string) => void; disabled?: boolean; demo?: boolean}) {
 const [open, setOpen] = useState(false), [text, setText] = useState(''), [listening, setListening] = useState(false), [error, setError] = useState(''), [seconds, setSeconds] = useState(0)
 const recognition = useRef<Recognition | null>(null), initial = useRef(''), launch = useRef<HTMLButtonElement>(null), dialog = useRef<HTMLDialogElement>(null)
 const ctor = (window as VoiceWindow).SpeechRecognition || (window as VoiceWindow).webkitSpeechRecognition
 const dispose = () => {const active = recognition.current; recognition.current = null; if (active) {active.onstart = null; active.onend = null; active.onresult = null; active.onerror = null; active.abort()} }
 useEffect(() => () => dispose(), [])
 useEffect(() => {if (!open) return; dialog.current?.showModal(); return () => {dialog.current?.close()}}, [open])
 useEffect(() => {if (!listening) return; const id = window.setInterval(() => setSeconds(x => x + 1), 1000); return () => clearInterval(id)}, [listening])
 const close = () => {dispose(); setListening(false); setOpen(false); launch.current?.focus()}
 const start = () => {
  if (!ctor || !window.isSecureContext) {setError('当前浏览器不能语音转文字，请手动输入。'); return}
  if (!navigator.onLine) {setError('当前离线，请手动输入；文字确认后仍可保留在本机。'); return}
  dispose(); initial.current = text; setError(''); setSeconds(0)
  const active = new ctor(); recognition.current = active; active.lang = 'zh-CN'; active.continuous = true; active.interimResults = true
  active.onstart = () => {if (recognition.current === active) setListening(true)}
  active.onend = () => {if (recognition.current === active) setListening(false)}
  active.onresult = event => {if (recognition.current !== active) return; const result = Array.from(event.results).map(item => item[0].transcript).join(''); setText([initial.current, result].filter(Boolean).join('\n').slice(0, 2000))}
  active.onerror = event => {if (recognition.current !== active) return; setListening(false); setError(event.error === 'not-allowed' ? '麦克风权限未开放，可继续手动输入。' : '语音未能完成，已保留文字；请重试或手动输入。')}
  try {active.start()} catch {setListening(false); setError('语音服务无法启动，请手动输入。')}
 }
 return <><button ref={launch} type="button" className="mw-voice-inline" disabled={disabled} onClick={() => {setText(''); setError(''); setSeconds(0); setOpen(true)}}><MobileIcon name="mic"/>{label}</button>
 {open && <dialog ref={dialog} className="mw-dialog mw-voice-dialog" onCancel={event => {event.preventDefault(); close()}} aria-label={label}>
  <header><h2>{label}</h2><button type="button" onClick={close} aria-label="关闭语音录入"><MobileIcon name="close"/></button></header>
  <p>转成文字后请核对。数量、单位、桩号等内容不会自动填入业务字段。</p>
  <div className={`mw-recording ${listening ? 'recording' : ''}`}><MobileIcon name="mic"/><strong role="status">{listening ? `录音中 ${seconds}秒` : '准备记录现场情况'}</strong></div>
  {error && <p className="message error" role="alert">{error}</p>}
  {!ctor || !window.isSecureContext ? <p className="mw-muted">此环境不支持语音转文字，可在下面手动输入。</p> : <><p className="mw-muted">语音由浏览器服务处理，可能需要联网。</p><button type="button" className="primary-button" disabled={!navigator.onLine} onClick={() => {if (listening) recognition.current?.stop(); else start()}}>{listening ? '停止并核对文字' : '开始语音录入'}</button></>}
  {demo && <button type="button" className="secondary-button" disabled={listening} onClick={() => setText('示例转写：3号桥墩临边防护已补齐，需补拍全景照片后提交复查。')}>载入示例转写</button>}
  <label>核对文字<textarea autoFocus aria-label="语音转写文字" value={text} maxLength={2000} rows={5} disabled={listening} onChange={event => setText(event.target.value)}/></label>
  <footer><button type="button" className="secondary-button" onClick={close}>取消</button><button type="button" className="primary-button" disabled={!text.trim() || listening} onClick={() => {onConfirm(text.trim()); close()}}>确认并填入</button></footer>
 </dialog>}</>
}
