import axios from 'axios'

export interface DeadlineCandidate {
  id: string
  category: string
  expression: string
  kind: 'exact' | 'partial' | 'relative'
  suggested_date: string | null
  note: string
  page: number
  char_start: number
  char_end: number
  quote: string
}

export interface DeadlineResult {
  filename: string
  page_count: number
  candidates: DeadlineCandidate[]
  warnings: string[]
}

export interface DeadlineDraft {
  title: string
  due_date: string
  confirmed: boolean
}

export type ReminderDays = 0 | 1 | 3 | 7

export async function extractDeadlines(file: File | null, text: string): Promise<DeadlineResult> {
  const data = new FormData()
  if (file) data.append('file', file)
  else data.append('text', text)
  return (await axios.post<DeadlineResult>('/api/deadlines/extract', data)).data
}

export async function downloadDeadlineCalendar(result: DeadlineResult, drafts: Record<string, DeadlineDraft>, reminderDays: ReminderDays) {
  const events = result.candidates.flatMap((candidate) => {
    const draft = drafts[candidate.id]
    if (!draft?.confirmed || !draft.due_date || !draft.title.trim()) return []
    return [{ title: draft.title.trim(), due_date: draft.due_date, confirmed: true,
      source: `${result.filename} · 第 ${candidate.page} 页 · 原文时间：${candidate.expression}\n${candidate.quote}`.slice(0, 1000) }]
  })
  if (!events.length) throw new Error('请先确认至少一个日期和事件名称。')
  const response = await axios.post<Blob>('/api/deadlines/calendar', { events, reminder_days: reminderDays }, { responseType: 'blob' })
  const url = URL.createObjectURL(response.data)
  const link = document.createElement('a')
  link.href = url
  link.download = 'contract-deadlines.ics'
  document.body.appendChild(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export async function deadlineError(error: unknown): Promise<string> {
  if (axios.isAxiosError(error)) {
    let body = error.response?.data
    if (body instanceof Blob) {
      try { body = JSON.parse(await body.text()) } catch { body = null }
    }
    if (typeof body?.detail === 'string') return body.detail
    if (Array.isArray(body?.detail)) return '提交的数据格式无效，请检查日期及事件名称。'
    if (!error.response) return '无法连接后端，请确认服务已启动。'
  }
  return error instanceof Error ? error.message : '处理失败，请重试。'
}
