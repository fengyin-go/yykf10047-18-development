import { request } from './client'

export type CheckRecord = {
  id: number
  record_type: 'source' | 'entry' | 'check' | 'claim'
  状态: string
  [field: string]: unknown
}

export type ImportResult = {
  ok: boolean
  message: string
  source?: CheckRecord
  added_entries?: CheckRecord[]
  skipped_entries?: CheckRecord[]
  conflict_checks?: CheckRecord[]
}

async function readJson(response: Response): Promise<{ ok: boolean; message: string; entry?: CheckRecord }> {
  return (await response.json()) as { ok: boolean; message: string; entry?: CheckRecord }
}

/** 四类记录共用的分页查询；filters 直接映射为查询参数。 */
export async function listCheckRecords(
  recordType: CheckRecord['record_type'],
  filters: Record<string, string> = {},
): Promise<{ items: CheckRecord[]; total: number }> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const response = await request(`/api/reagent-check/records/${recordType}?${query}`)
  if (!response.ok) throw new Error('对照单数据读取失败')
  return (await response.json()) as { items: CheckRecord[]; total: number }
}

/** 原表 CSV 文本直传（不走 multipart），同一内容重复上传后端会按指纹跳过。 */
export async function importSheet(filename: string, content: string): Promise<ImportResult> {
  const response = await request(
    `/api/reagent-check/import?filename=${encodeURIComponent(filename)}`,
    { method: 'POST', headers: { 'Content-Type': 'text/csv' }, body: content },
  )
  if (!response.ok) {
    const detail = (await response.json()) as { detail?: string }
    throw new Error(detail.detail ?? '原表导入失败')
  }
  return (await response.json()) as ImportResult
}

export async function createClaim(entryId: number, receiver: string, usage: string) {
  const response = await request('/api/reagent-check/claims', {
    method: 'POST',
    body: JSON.stringify({ entry_id: entryId, receiver, usage }),
  })
  if (!response.ok) throw new Error(((await response.json()) as { detail: string }).detail)
  return readJson(response)
}

export async function confirmClaim(
  claimId: number,
  evidenceSource: string,
  remark: string,
): Promise<{ ok: boolean; message: string; entry?: CheckRecord }> {
  const response = await request(`/api/reagent-check/claims/${claimId}/confirm`, {
    method: 'POST',
    body: JSON.stringify({ evidence_source: evidenceSource, remark }),
  })
  if (!response.ok) throw new Error(((await response.json()) as { detail: string }).detail)
  return readJson(response)
}

export async function returnClaim(claimId: number, reason: string) {
  const response = await request(`/api/reagent-check/claims/${claimId}/return`, {
    method: 'POST',
    body: JSON.stringify({ reason }),
  })
  if (!response.ok) throw new Error(((await response.json()) as { detail: string }).detail)
  return readJson(response)
}

export async function supplementClaim(claimId: number, note: string) {
  const response = await request(`/api/reagent-check/claims/${claimId}/supplement`, {
    method: 'POST',
    body: JSON.stringify({ note }),
  })
  if (!response.ok) throw new Error(((await response.json()) as { detail: string }).detail)
  return readJson(response)
}

export async function reviewCheck(checkId: number, conclusion: string) {
  const response = await request(`/api/reagent-check/checks/${checkId}/review`, {
    method: 'POST',
    body: JSON.stringify({ conclusion }),
  })
  if (!response.ok) throw new Error(((await response.json()) as { detail: string }).detail)
  return readJson(response)
}

export const SHEET_COLUMNS = ['试剂名称', '批次编号', '瓶身号', '有效期限', '交接班次', '原表行号']
