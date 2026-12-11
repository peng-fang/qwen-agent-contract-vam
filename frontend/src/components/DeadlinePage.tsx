import { useState } from 'react'
import { Button } from './ui/button'
import { Card, CardContent, CardHeader, CardTitle } from './ui/card'
import { deadlineError, downloadDeadlineCalendar, extractDeadlines, type DeadlineDraft, type DeadlineResult, type ReminderDays } from '@/lib/deadlines'

const example = `第一条 合同有效期自2027年1月1日起至2027年12月31日止。
第二条 如任一方不续约，应于合同到期前30天书面通知对方。
第三条 乙方应在2027年3月15日前完成交付；甲方在收到货物后5个工作日内验收。
第四条 退款申请须在服务开始后7天内提出。
第五条 每月5日缴纳租金。`

const inputClass = 'w-full rounded border bg-background px-3 py-2 text-sm'
const kindLabels = { exact: '完整日期', partial: '周期或不完整日期', relative: '相对期限' }

function localToday(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}-${String(now.getDate()).padStart(2, '0')}`
}

export function DeadlinePage() {
  const [inputMode, setInputMode] = useState<'file' | 'text'>('file')
  const [file, setFile] = useState<File | null>(null)
  const [text, setText] = useState('')
  const [result, setResult] = useState<DeadlineResult | null>(null)
  const [drafts, setDrafts] = useState<Record<string, DeadlineDraft>>({})
  const [reminderDays, setReminderDays] = useState<ReminderDays>(3)
  const [busy, setBusy] = useState<'extract' | 'export' | ''>('')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const confirmed = result?.candidates.filter((candidate) => drafts[candidate.id]?.confirmed).length ?? 0
  const today = localToday()

  function clearResult() {
    setResult(null); setDrafts({}); setError(''); setNotice('')
  }

  function changeMode(mode: 'file' | 'text') {
    setInputMode(mode); clearResult()
  }

  async function extract() {
    if (inputMode === 'file' ? !file : !text.trim()) { setError('请先选择合同文件或输入原文。'); return }
    clearResult(); setBusy('extract')
    try {
      const data = await extractDeadlines(inputMode === 'file' ? file : null, text)
      setResult(data)
      setDrafts(Object.fromEntries(data.candidates.map((c) => [c.id, {
        title: `${c.category}：${c.expression.replace(/\s+/g, ' ')}`,
        due_date: c.suggested_date ?? '', confirmed: false,
      }])))
    } catch (e) { setError(await deadlineError(e)) } finally { setBusy('') }
  }

  function edit(id: string, patch: Partial<DeadlineDraft>) {
    setDrafts((current) => ({ ...current, [id]: { ...current[id], confirmed: false, ...patch } }))
    setNotice('')
  }

  async function exportCalendar() {
    if (!result) return
    setBusy('export'); setError(''); setNotice('')
    try {
      await downloadDeadlineCalendar(result, drafts, reminderDays)
      setNotice(`已导出 ${confirmed} 项。可将 .ics 文件导入支持日历文件的应用；通知是否生效取决于日历应用。`)
    } catch (e) { setError(await deadlineError(e)) } finally { setBusy('') }
  }

  return <div className="space-y-5">
    <Card><CardHeader><CardTitle>合同关键期限日历</CardTitle></CardHeader><CardContent className="space-y-4">
      <p className="text-sm text-muted-foreground">找出到期、续约通知、退款申请、交付验收等时间表达，保留合同原文与页码。逐项确认事件名称、实际日期后导出日历；工作日、相对期限及循环日期不会自动推算。</p>
      <fieldset disabled={!!busy} className="space-y-3">
        <div className="flex flex-wrap gap-2">
          <Button variant={inputMode === 'file' ? 'default' : 'outline'} onClick={() => changeMode('file')}>上传合同</Button>
          <Button variant={inputMode === 'text' ? 'default' : 'outline'} onClick={() => changeMode('text')}>粘贴原文</Button>
          <Button variant="outline" onClick={() => { changeMode('text'); setText(example) }}>填入期限示例</Button>
        </div>
        {inputMode === 'file' ? <label className="block space-y-2 text-sm">
          <span>选择合同（PDF / TXT / MD，最大 10 MB）</span>
          <input aria-label="期限合同文件" type="file" accept=".pdf,.txt,.md" className="block max-w-full text-sm" onChange={(e) => { setFile(e.target.files?.[0] ?? null); clearResult() }} />
          {file && <span className="block text-xs text-muted-foreground">{file.name}</span>}
        </label> : <label className="block space-y-2 text-sm"><span>合同原文</span>
          <textarea aria-label="合同期限原文" value={text} onChange={(e) => { setText(e.target.value); clearResult() }} rows={7} className={inputClass} placeholder="例如：合同到期前30天书面通知。" />
        </label>}
        <Button onClick={() => void extract()} disabled={!!busy || (inputMode === 'file' ? !file : !text.trim())}>{busy === 'extract' ? '提取中…' : '提取期限候选'}</Button>
      </fieldset>
    </CardContent></Card>
    {error && <p role="alert" className="rounded border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p>}
    {result && <Card><CardHeader><CardTitle>核对期限</CardTitle></CardHeader><CardContent className="space-y-4">
      <p className="text-sm text-muted-foreground">{result.filename} · {result.page_count} 页 · 提取 {result.candidates.length} 项 · 已确认 {confirmed} 项。确认前请核对起算条件、例外条款和实际日期。</p>
      {result.warnings.map((warning) => <p key={warning} className="rounded bg-amber-50 p-3 text-sm text-amber-900">{warning}</p>)}
      {!result.candidates.length && <p className="rounded border p-3 text-sm">未找到符合规则的时间表达。可粘贴相关条款重新提取；这不意味着合同没有时间义务。</p>}
      {result.candidates.map((candidate, index) => {
        const draft = drafts[candidate.id]
        if (!draft) return null
        const past = !!draft.due_date && draft.due_date < today
        return <article key={candidate.id} className="space-y-3 rounded-lg border p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="font-medium">{index + 1}. {candidate.category} · {candidate.expression}</h3>
            <span className="rounded-full bg-muted px-3 py-1 text-xs">{kindLabels[candidate.kind]} · {draft.confirmed ? '已确认' : '待确认'}</span>
          </div>
          <div className="rounded bg-muted/40 p-3 text-sm"><span className="text-xs font-medium">原文证据 · 第 {candidate.page} 页</span><p className="mt-1 whitespace-pre-wrap break-words">{candidate.quote}</p></div>
          <p className="text-xs text-muted-foreground">{candidate.note}</p>
          <fieldset disabled={!!busy} className="grid items-end gap-3 md:grid-cols-[minmax(0,1fr)_220px_auto]">
            <label className="space-y-1 text-sm"><span>事件名称</span><input maxLength={120} className={inputClass} value={draft.title} onChange={(e) => edit(candidate.id, { title: e.target.value })} /></label>
            <label className="space-y-1 text-sm"><span>实际日期</span><input className={inputClass} type="date" min="1900-01-01" max="9999-12-30" value={draft.due_date} onChange={(e) => edit(candidate.id, { due_date: e.target.value })} /></label>
            <label className="flex items-center gap-2 py-2 text-sm"><input type="checkbox" checked={draft.confirmed} disabled={!draft.title.trim() || !draft.due_date || draft.due_date < '1900-01-01' || draft.due_date > '9999-12-30'} onChange={(e) => edit(candidate.id, { confirmed: e.target.checked })} />确认此事件</label>
          </fieldset>
          {past && <p className="text-xs text-amber-800">该日期已过去，请核对是否仍需记录。</p>}
        </article>
      })}
      {!!result.candidates.length && <div className="flex flex-wrap items-end gap-3 border-t pt-4">
        <label className="space-y-1 text-sm"><span>日历提醒</span><select className={inputClass} value={reminderDays} disabled={!!busy} onChange={(e) => setReminderDays(Number(e.target.value) as ReminderDays)}><option value={0}>不设置提醒</option><option value={1}>提前 1 天</option><option value={3}>提前 3 天</option><option value={7}>提前 7 天</option></select></label>
        <Button disabled={!!busy || confirmed === 0} onClick={() => void exportCalendar()}>{busy === 'export' ? '导出中…' : `导出已确认 ${confirmed} 项 (.ics)`}</Button>
      </div>}
      {notice && <p role="status" className="rounded border p-3 text-sm">{notice}</p>}
      <p className="text-xs text-muted-foreground">日历文件包含已选条目的原文证据。导入前请确认是否适合与日历服务共享；此工具不判断法律上的有效期或义务是否成立。</p>
    </CardContent></Card>}
  </div>
}
