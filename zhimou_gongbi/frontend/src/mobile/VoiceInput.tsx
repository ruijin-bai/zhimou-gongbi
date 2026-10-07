import {VoiceSceneIcon} from './VoiceSceneIcon'
import './voiceScene.css'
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
export function VoiceInput({label = '语音补充说明', onConfirm, disabled = false, demo = false, scene = false, onClose, destination = '采集页现场说明', maxLength = 2000}: {destination?: string;label?: string; onConfirm: (text: string) => void; disabled?: boolean; demo?: boolean;scene?:boolean;onClose?:()=>void;maxLength?:number}) {
 const [open, setOpen] = useState(scene), [text, setText] = useState(''), [listening, setListening] = useState(false), [error, setError] = useState(''), [seconds, setSeconds] = useState(0)
 const recognition = useRef<Recognition | null>(null), initial = useRef(''), launch = useRef<HTMLButtonElement>(null), dialog = useRef<HTMLDialogElement>(null)
 const ctor = (window as VoiceWindow).SpeechRecognition || (window as VoiceWindow).webkitSpeechRecognition
 const dispose = () => {const active = recognition.current; recognition.current = null; if (active) {active.onstart = null; active.onend = null; active.onresult = null; active.onerror = null; active.abort()} }
 useEffect(() => () => dispose(), [])
 useEffect(() => {if (!open) return; dialog.current?.showModal(); return () => {dialog.current?.close()}}, [open])
 useEffect(() => {if (!listening) return; const id = window.setInterval(() => setSeconds(x => x + 1), 1000); return () => clearInterval(id)}, [listening])
 const close = () => {dispose(); setListening(false); setOpen(false); launch.current?.focus();onClose?.()}
 const start = () => {
  if (!ctor || !window.isSecureContext) {setError('当前浏览器不能语音转文字，请手动输入。'); return}
  if (!navigator.onLine) {setError('当前离线，请手动输入；文字确认后仍可保留在本机。'); return}
  dispose(); initial.current = text; setError(''); setSeconds(0)
  const active = new ctor(); recognition.current = active; active.lang = 'zh-CN'; active.continuous = true; active.interimResults = true
  active.onstart = () => {if (recognition.current === active) setListening(true)}
  active.onend = () => {if (recognition.current === active) setListening(false)}
  active.onresult = event => {if (recognition.current !== active) return; const result = Array.from(event.results).map(item => item[0].transcript).join(''); setText([initial.current, result].filter(Boolean).join('\n').slice(0, maxLength))}
  active.onerror = event => {if (recognition.current !== active) return; setListening(false); setError(event.error === 'not-allowed' ? '麦克风权限未开放，可继续手动输入。' : '语音未能完成，已保留文字；请重试或手动输入。')}
  try {active.start()} catch {setListening(false); setError('语音服务无法启动，请手动输入。')}
 }
 return <>{!scene&&<button ref={launch} type="button" className="mw-voice-inline" disabled={disabled} onClick={() => {setText(''); setError(''); setSeconds(0); setOpen(true)}}><MobileIcon name="mic"/>{label}</button>}
 {open && <dialog ref={dialog} className={`mw-dialog mw-voice-dialog ${scene?'mv-scene':''}`} onCancel={event => {event.preventDefault(); close()}} aria-label={label} data-review={scene&&text.trim()?'true':'false'}>
  {scene&&<div className="mv-handle"/>}<header><h2>{label}</h2><button type="button" onClick={close} aria-label="关闭语音录入"><MobileIcon name="close"/></button></header>
  {scene?(demo&&<p className="mv-demo">示例</p>):<p>转成文字后请核对。数量、单位、桩号等内容不会自动填入业务字段。</p>}
  <div className={`mw-recording ${listening ? 'recording' : ''}`}>{scene?<span className="mv-status-icon"><VoiceSceneIcon/></span>:<MobileIcon name="mic"/>}<strong role="status">{listening ? `录音中 ${seconds}秒` : text.trim()?'转写完成，请核对文字':'说说施工进展、现场情况或异常'}</strong></div>
  {scene&&maxLength<=0&&<p role="alert">现场说明已达到字数上限，请先整理原文字。</p>}{error && <p className="message error" role="alert">{error}</p>}
  {!ctor || !window.isSecureContext ? <p className="mw-muted">此环境不支持语音转文字，可在下面手动输入。</p> : <><p className="mw-muted">语音由浏览器服务处理，可能需要联网。</p><button type="button" className={scene?'primary-button mv-record-action':'primary-button'} disabled={disabled||maxLength<=0||!navigator.onLine} onClick={() => {if (listening) recognition.current?.stop(); else start()}}>{scene?(listening?'结束录音':text.trim()?'重新录音':'开始录音'):(listening?'停止并核对文字':'开始语音录入')}</button></>}
  {demo && <button type="button" className={scene?'secondary-button mv-example-action':'secondary-button'} disabled={disabled||maxLength<=0||listening} onClick={() => setText('3号桥墩施工平台已完成清理，临边防护正在补齐，稍后补拍整改全景照片。'.slice(0,maxLength))}>载入示例转写</button>}
  <label>{scene?'现场说明':'核对文字'}<textarea autoFocus aria-label="语音转写文字" value={text} maxLength={maxLength} rows={4} placeholder={scene?'录音后核对文字，也可直接输入现场情况':undefined} disabled={listening} onChange={event => setText(event.target.value)}/></label>
  {scene&&<><p className="mv-count">{text.length}/{maxLength}</p><p className="mv-guide">可修改文字；确认后追加到{destination}</p></>}<footer>{!scene&&<button type="button" className="secondary-button" onClick={close}>取消</button>}<button type="button" className="primary-button" disabled={disabled||!text.trim() || listening} onClick={() => {onConfirm(text.trim()); close()}}>{scene?'带入现场说明':'确认并填入'}</button></footer>
 {scene&&<p className="mv-foot">不会自动上传、提交整改或填写日报</p>}</dialog>}</>
}
