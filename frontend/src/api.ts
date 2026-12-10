// Types and calls for the FastAPI backend (see docs/ARCHITECTURE.md section 5).

export type Severity = 'critical' | 'warning' | 'notice'
export type Category = 'meta' | 'content' | 'links' | 'performance' | 'technical'
export type AuditStatus = 'queued' | 'running' | 'completed' | 'failed'

export interface AuditSummary {
  id: number
  project_id: number
  status: AuditStatus
  device: 'desktop' | 'mobile'
  max_pages: number
  max_depth: number
  pages_crawled: number
  score: number | null
  category_scores: Record<Category, number> | null
  error: string | null
  created_at: string
  started_at: string | null
  finished_at: string | null
}

export interface AuditDetail extends AuditSummary {
  root_url: string
  project_name: string
  issue_counts: Record<Severity, number>
  category_counts: Partial<Record<Category, number>>
  broken_links: number
  avg_load_ms: number | null
  avg_lcp_ms: number | null
  avg_cls: number | null
  avg_tbt_ms: number | null
}

export interface User {
  id: number
  email: string
}

export interface ScheduleSettings {
  schedule: 'off' | 'daily' | 'weekly'
  device: 'desktop' | 'mobile'
  max_pages: number
  max_depth: number
  alerts_enabled: boolean
}

export interface CompareIssue {
  rule_id: string
  title: string
  severity: Severity
  page_url: string | null
  message: string
  new_page: boolean
}

export interface Comparison {
  base: AuditSummary
  current: AuditSummary
  score_change: number
  new: CompareIssue[]
  fixed: CompareIssue[]
  unchanged: number
  not_rechecked: number
}

export interface Project {
  id: number
  name: string
  root_url: string
  created_at: string
  schedule: 'off' | 'daily' | 'weekly'
  schedule_device: 'desktop' | 'mobile'
  schedule_max_pages: number
  schedule_max_depth: number
  next_run_at: string | null
  alerts_enabled: boolean
  latest_audit: AuditSummary | null
}

export interface PageRow {
  id: number
  url: string
  final_url: string
  status_code: number | null
  depth: number
  title: string | null
  meta_description: string | null
  canonical: string | null
  h1: string | null
  h1_count: number
  word_count: number
  image_count: number
  images_missing_alt: number
  is_indexable: boolean
  ttfb_ms: number | null
  load_ms: number | null
  lcp_ms: number | null
  tbt_ms: number | null
  cls: number | null
  page_bytes: number | null
  request_count: number | null
  error: string | null
  issue_count: number
}

export interface Issue {
  id: number
  page_id: number | null
  page_url: string | null
  rule_id: string
  category: Category
  severity: Severity
  message: string
  details: Record<string, unknown> | null
}

export interface PageDetail extends PageRow {
  issues: Issue[]
}

export interface RuleGroup {
  rule_id: string
  title: string
  category: Category
  severity: Severity
  fix: string
  pages_affected: number
  site_wide: boolean
}

export const affectedLabel = (g: RuleGroup) =>
  g.site_wide && g.pages_affected === 0
    ? 'Whole site'
    : `${g.pages_affected} ${g.pages_affected === 1 ? 'page' : 'pages'}`

export interface LinkRow {
  id: number
  source_page_id: number
  source_url: string | null
  target_url: string
  is_internal: boolean
  status_code: number | null
  redirect_hops: number
  final_url: string | null
  error: string | null
}

export interface Paginated<T> {
  items: T[]
  total: number
  page: number
  page_size: number
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

type Params = Record<string, string | number | boolean | null | undefined>

function withParams(path: string, params?: Params): string {
  if (!params) return path
  const query = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== '') query.set(key, String(value))
  }
  const text = query.toString()
  return text ? `${path}?${text}` : path
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`/api${path}`, {
    ...init,
    headers: { 'Content-Type': 'application/json', ...init?.headers },
  })
  if (!response.ok) {
    // A session that ended sends the user back to the sign-in screen.
    if (response.status === 401 && !path.startsWith('/auth/')) window.dispatchEvent(new Event('signed-out'))
    let message = `Request failed (${response.status})`
    try {
      const body = await response.json()
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* not JSON */
    }
    throw new ApiError(response.status, message)
  }
  return response.status === 204 ? (undefined as T) : response.json()
}

export const api = {
  me: () => request<User>('/auth/me'),
  login: (email: string, password: string) =>
    request<User>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) }),
  register: (email: string, password: string) =>
    request<User>('/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) }),
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  setSchedule: (projectId: number, body: ScheduleSettings) =>
    request<Project>(`/projects/${projectId}/schedule`, { method: 'PUT', body: JSON.stringify(body) }),
  compare: (auditId: number, base?: number) =>
    request<Comparison>(withParams(`/audits/${auditId}/compare`, { base })),
  pdfUrl: (auditId: number) => `/api/audits/${auditId}/report.pdf`,
  listProjects: () => request<Project[]>('/projects'),
  getProject: (id: number) => request<Project>(`/projects/${id}`),
  createProject: (name: string, root_url: string) =>
    request<Project>('/projects', { method: 'POST', body: JSON.stringify({ name, root_url }) }),
  deleteProject: (id: number) => request<void>(`/projects/${id}`, { method: 'DELETE' }),

  startAudit: (projectId: number, body: { device: string; max_pages: number; max_depth: number }) =>
    request<AuditSummary>(`/projects/${projectId}/audits`, { method: 'POST', body: JSON.stringify(body) }),
  listAudits: (projectId: number) => request<AuditSummary[]>(`/projects/${projectId}/audits`),
  getAudit: (id: number) => request<AuditDetail>(`/audits/${id}`),

  listPages: (auditId: number, params?: Params) =>
    request<Paginated<PageRow>>(withParams(`/audits/${auditId}/pages`, params)),
  getPage: (auditId: number, pageId: number) => request<PageDetail>(`/audits/${auditId}/pages/${pageId}`),
  listIssues: (auditId: number, params?: Params) =>
    request<Paginated<Issue>>(withParams(`/audits/${auditId}/issues`, params)),
  issueGroups: (auditId: number) => request<RuleGroup[]>(`/audits/${auditId}/issue-groups`),
  listLinks: (auditId: number, params?: Params) =>
    request<Paginated<LinkRow>>(withParams(`/audits/${auditId}/links`, params)),
  csvUrl: (auditId: number) => `/api/audits/${auditId}/report.csv`,
}
