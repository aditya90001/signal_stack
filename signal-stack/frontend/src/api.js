const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? 'http://localhost:8000'

async function requestJSON(path, options = {}) {
  const response = await fetch(`${API_BASE_URL}${path}`, options)
  const body = await response.json().catch(() => ({}))
  if (!response.ok) {
    const detail = typeof body.detail === 'string' ? body.detail : null
    throw new Error(detail ?? `Request failed (${response.status})`)
  }
  return body
}

function jsonOptions(method, body) {
  return {
    method,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  }
}

export function getApiHealth() {
  return requestJSON('/health')
}

export function getDatabaseHealth() {
  return requestJSON('/health/database')
}

export function getCompanies() {
  return requestJSON('/companies')
}

export function createCompany(company) {
  return requestJSON('/companies', jsonOptions('POST', company))
}

export function researchCompany(companyId) {
  return requestJSON(`/companies/${encodeURIComponent(companyId)}/research`, {
    method: 'POST',
  })
}

export function getCompanyProfile(companyId) {
  return requestJSON(`/companies/${encodeURIComponent(companyId)}/profile`)
}

export function updateProfileField(companyId, field, value) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/profile/${encodeURIComponent(field)}`,
    jsonOptions('PUT', { value }),
  )
}

export function getInterviewNext(companyId) {
  const search = new URLSearchParams({ company_id: companyId })
  return requestJSON(`/interview/next?${search}`)
}

export function getInterviewHistory(companyId) {
  const search = new URLSearchParams({ company_id: companyId })
  return requestJSON(`/interview/history?${search}`)
}

export function submitInterviewAnswer(payload) {
  return requestJSON('/interview/answer', jsonOptions('POST', payload))
}

export function discoverSources(companyId) {
  return requestJSON(`/companies/${encodeURIComponent(companyId)}/sources/discover`, {
    method: 'POST',
  })
}

export function getSources(companyId, category) {
  const search = new URLSearchParams()
  if (category) search.set('category', category)
  const suffix = search.toString() ? `?${search}` : ''
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/sources${suffix}`,
  )
}

export function getCompetitors(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/competitors`,
  )
}

export function addSource(companyId, source) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/sources`,
    jsonOptions('POST', source),
  )
}

export function updateSourceStatus(companyId, sourceId, status) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/sources/${encodeURIComponent(sourceId)}`,
    jsonOptions('PUT', { status }),
  )
}

export function removeSource(companyId, sourceId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/sources/${encodeURIComponent(sourceId)}`,
    { method: 'DELETE' },
  )
}

export function approveAllSources(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/sources/approve-all`,
    { method: 'POST' },
  )
}

export function startCrawl(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/crawls`,
    { method: 'POST' },
  )
}

export function getCrawls(companyId) {
  return requestJSON(`/companies/${encodeURIComponent(companyId)}/crawls`)
}

export function runAnalysis(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/analysis/run`,
    { method: 'POST' },
  )
}

export function getDevelopments(companyId, filters = {}) {
  const search = new URLSearchParams()
  Object.entries(filters).forEach(([key, value]) => {
    if (value !== '' && value !== null && value !== undefined) {
      search.set(key, value)
    }
  })
  const suffix = search.toString() ? `?${search}` : ''
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/developments${suffix}`,
  )
}

export function getAnalysisReviewQueue(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/analysis/review-queue`,
  )
}

export function getCustomerSignals(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/customer-signals`,
  )
}

export function uploadInternalFile(companyId, file, isSynthetic) {
  const form = new FormData()
  form.append('file', file)
  form.append('is_synthetic', String(isSynthetic))
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/internal-uploads`,
    { method: 'POST', body: form },
  )
}

export function getInternalFindings(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/internal-findings`,
  )
}

export function generateBrief(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/briefs/generate`,
    { method: 'POST' },
  )
}

export function getBriefs(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/briefs`,
  )
}

export function getBriefActions(briefId) {
  return requestJSON(`/briefs/${encodeURIComponent(briefId)}/actions`)
}

export function updateBriefAction(actionId, payload) {
  return requestJSON(
    `/brief-actions/${encodeURIComponent(actionId)}`,
    jsonOptions('PATCH', payload),
  )
}

export function getSettings(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/settings`,
  )
}

export function updateSettings(companyId, payload) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/settings`,
    jsonOptions('PUT', payload),
  )
}

export function runAudit(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/audit`,
    { method: 'POST' },
  )
}

export function getAuditReports(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/audit-reports`,
  )
}

export function reassessCompany(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/reassess`,
    { method: 'POST' },
  )
}

export function runWeeklyJob(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/jobs/weekly`,
    { method: 'POST' },
  )
}

export function runMonthlyJob(companyId) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/jobs/monthly`,
    { method: 'POST' },
  )
}

export function scheduleTestJob(companyId, minutes = 2) {
  return requestJSON(
    `/companies/${encodeURIComponent(companyId)}/jobs/test-schedule?minutes=${minutes}`,
    { method: 'POST' },
  )
}

export function getFailures(companyId) {
  const search = companyId ? `?company_id=${encodeURIComponent(companyId)}` : ''
  return requestJSON(`/failures${search}`)
}
