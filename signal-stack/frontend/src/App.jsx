import { useEffect, useState } from 'react'
import {
  createCompany,
  addSource,
  approveAllSources,
  discoverSources,
  getApiHealth,
  getAnalysisReviewQueue,
  getCompanies,
  getCompanyProfile,
  getCompetitors,
  getCrawls,
  getCustomerSignals,
  getDatabaseHealth,
  getDevelopments,
  getInternalFindings,
  generateBrief,
  getBriefs,
  getBriefActions,
  getSettings,
  getAuditReports,
  getFailures,
  reassessCompany,
  runAudit,
  runMonthlyJob,
  runWeeklyJob,
  scheduleTestJob,
  updateBriefAction,
  updateSettings,
  getInterviewHistory,
  getInterviewNext,
  getSources,
  removeSource,
  researchCompany,
  submitInterviewAnswer,
  startCrawl,
  runAnalysis,
  uploadInternalFile,
  updateProfileField,
  updateSourceStatus,
} from './api'

const navigation = [
  'Overview',
  'Company setup',
  'Profile',
  'Interview',
  'Signal Stack',
  'Sources',
  'Intelligence feed',
  'Monday brief',
  'Settings',
]

const fieldLabels = {
  business_summary: 'Business summary',
  products_services: 'Products and services',
  customer_segments: 'Customer segments',
  positioning: 'Positioning',
  industry: 'Industry',
  business_model: 'Business model',
  customer_problems: 'Customer problems',
  competitors_substitutes: 'Competitors and substitutes',
  market_changes: 'Market changes',
  material_risks: 'Material risks',
  growth_priorities: 'Growth priorities',
  internal_data: 'Internal data',
  decisions_to_support: 'Decisions to support',
}

const topicLabels = {
  business_lines_revenue: 'Business lines and revenue',
  top_customer_segments: 'Top customer segments',
  customer_problems: 'Customer problems',
  why_customers_choose_you: 'Why customers choose you',
  competitors_substitutes: 'Competitors and substitutes',
  market_changes: 'Market changes',
  material_risks: 'Material risks',
  growth_priorities: 'Growth priorities',
  internal_data: 'Internal data',
  decisions_to_support: 'Decisions to support',
}

function StatusBadge({ status }) {
  const style =
    status === 'verified'
      ? 'bg-emerald-950 text-emerald-300'
      : status === 'founder_stated'
        ? 'bg-violet-950 text-violet-300'
        : 'bg-amber-950 text-amber-300'
  const label =
    status === 'verified'
      ? 'Verified'
      : status === 'founder_stated'
        ? 'Founder-stated'
        : 'Assumption'

  return <span className={`rounded-full px-2.5 py-1 text-xs ${style}`}>{label}</span>
}

function ProfileEditor({ field, onSave }) {
  const [value, setValue] = useState(field.value)
  const [saving, setSaving] = useState(false)

  async function handleSave() {
    setSaving(true)
    await onSave(field.field, value)
    setSaving(false)
  }

  return (
    <tr className="border-t border-slate-800 align-top">
      <th scope="row" className="px-4 py-4 text-left font-medium text-slate-200">
        {fieldLabels[field.field] ?? field.field}
      </th>
      <td className="px-4 py-4">
        <textarea
          aria-label={`${fieldLabels[field.field] ?? field.field} value`}
          className="min-h-24 w-full resize-y rounded-lg border border-slate-700 bg-slate-950 p-3 text-sm leading-6 text-slate-200 outline-none focus:border-cyan-600"
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
      </td>
      <td className="space-y-3 px-4 py-4">
        <StatusBadge status={field.status} />
        {field.status === 'verified' && field.evidence_url && (
          <a
            href={field.evidence_url}
            target="_blank"
            rel="noreferrer"
            className="block text-sm text-cyan-300 underline underline-offset-4"
          >
            View evidence
          </a>
        )}
        {field.status === 'verified' &&
          field.evidence_quote &&
          field.evidence_quote !== field.value && (
            <blockquote className="max-w-sm border-l-2 border-emerald-700 pl-3 text-sm italic leading-6 text-slate-400">
              “{field.evidence_quote}”
            </blockquote>
          )}
      </td>
      <td className="px-4 py-4">
        <button
          type="button"
          disabled={saving || value.trim() === field.value}
          onClick={handleSave}
          className="rounded-lg bg-cyan-700 px-3 py-2 text-sm font-medium text-white hover:bg-cyan-600 disabled:cursor-not-allowed disabled:opacity-50"
        >
          {saving ? 'Saving…' : 'Save as founder-stated'}
        </button>
      </td>
    </tr>
  )
}

function InterviewAnswerEditor({ item, onSave }) {
  const [value, setValue] = useState(item.answer ?? '')
  const [saving, setSaving] = useState(false)

  async function handleSave() {
    setSaving(true)
    await onSave(item.id, value.trim())
    setSaving(false)
  }

  return (
    <article className="rounded-xl border border-slate-800 bg-slate-900 p-5">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-medium">
          {topicLabels[item.topic] ?? item.topic}
        </h3>
        {item.is_followup && (
          <span className="rounded-full bg-cyan-950 px-2.5 py-1 text-xs text-cyan-300">
            Follow-up
          </span>
        )}
      </div>
      <p className="mt-3 text-sm leading-6 text-slate-300">{item.question}</p>
      {item.skipped && (
        <p className="mt-3 text-xs text-amber-300">This question was skipped.</p>
      )}
      <label className="mt-4 block text-sm text-slate-400">
        Edit answer
        <textarea
          aria-label={`Edit answer: ${item.question}`}
          className="mt-2 min-h-20 w-full resize-y rounded-lg border border-slate-700 bg-slate-950 p-3 leading-6 text-slate-200 outline-none focus:border-cyan-600"
          value={value}
          onChange={(event) => setValue(event.target.value)}
        />
      </label>
      <button
        type="button"
        disabled={saving || !value.trim() || value.trim() === item.answer}
        onClick={handleSave}
        className="mt-3 rounded-lg bg-cyan-700 px-3 py-2 text-sm font-medium text-white hover:bg-cyan-600 disabled:cursor-not-allowed disabled:opacity-50"
      >
        {saving ? 'Saving…' : 'Save answer'}
      </button>
    </article>
  )
}

function App() {
  const [activePage, setActivePage] = useState('Overview')
  const [apiStatus, setApiStatus] = useState('checking')
  const [databaseStatus, setDatabaseStatus] = useState('checking')
  const [companies, setCompanies] = useState([])
  const [selectedCompanyId, setSelectedCompanyId] = useState('')
  const [profile, setProfile] = useState([])
  const [interviewData, setInterviewData] = useState(null)
  const [interviewCompanyId, setInterviewCompanyId] = useState('')
  const [interviewHistory, setInterviewHistory] = useState([])
  const [historyCompanyId, setHistoryCompanyId] = useState('')
  const [answerDraft, setAnswerDraft] = useState('')
  const [interviewBusy, setInterviewBusy] = useState(false)
  const [companyName, setCompanyName] = useState('')
  const [companyUrl, setCompanyUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [profileCompanyId, setProfileCompanyId] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [sources, setSources] = useState([])
  const [competitors, setCompetitors] = useState([])
  const [crawlRuns, setCrawlRuns] = useState([])
  const [sourceCategory, setSourceCategory] = useState('all')
  const [sourcesLoading, setSourcesLoading] = useState(false)
  const [discoveryBusy, setDiscoveryBusy] = useState(false)
  const [crawlBusy, setCrawlBusy] = useState(false)
  const [developments, setDevelopments] = useState([])
  const [reviewQueue, setReviewQueue] = useState([])
  const [customerSignals, setCustomerSignals] = useState([])
  const [internalFindings, setInternalFindings] = useState([])
  const [feedLoadedKey, setFeedLoadedKey] = useState('')
  const [analysisBusy, setAnalysisBusy] = useState(false)
  const [uploadBusy, setUploadBusy] = useState(false)
  const [internalFile, setInternalFile] = useState(null)
  const [isSyntheticUpload, setIsSyntheticUpload] = useState(false)
  const [feedFilters, setFeedFilters] = useState({
    category: '',
    competitor_id: '',
    date_from: '',
    date_to: '',
    min_relevance: '',
    min_impact: '',
    verified_status: '',
  })
  const [newSource, setNewSource] = useState({
    name: '',
    url: '',
    category: 'customers',
    source_type: 'web',
    reason: '',
  })
  const [briefs, setBriefs] = useState([])
  const [briefActions, setBriefActions] = useState([])
  const [selectedBriefId, setSelectedBriefId] = useState('')
  const [briefBusy, setBriefBusy] = useState(false)
  const [settings, setSettings] = useState(null)
  const [settingsSaving, setSettingsSaving] = useState(false)
  const [auditReports, setAuditReports] = useState([])
  const [failures, setFailures] = useState([])
  const [reassessment, setReassessment] = useState(null)
  const profileLoading = Boolean(
    selectedCompanyId && profileCompanyId !== selectedCompanyId,
  )
  const interviewLoading = Boolean(
    activePage === 'Interview' &&
      selectedCompanyId &&
      interviewCompanyId !== selectedCompanyId,
  )
  const historyLoading = Boolean(
    selectedCompanyId && historyCompanyId !== selectedCompanyId,
  )
  const feedKey = `${selectedCompanyId}:${JSON.stringify(feedFilters)}`
  const feedDateRangeInvalid = Boolean(
    feedFilters.date_from &&
      feedFilters.date_to &&
      feedFilters.date_from > feedFilters.date_to,
  )
  const feedLoading =
    activePage === 'Intelligence feed' &&
    Boolean(selectedCompanyId) &&
    !feedDateRangeInvalid &&
    feedLoadedKey !== feedKey

  useEffect(() => {
    getApiHealth()
      .then(() => setApiStatus('connected'))
      .catch(() => setApiStatus('unavailable'))

    getDatabaseHealth()
      .then((health) => {
        setDatabaseStatus(health.pgvector_enabled ? 'connected' : 'pgvector missing')
      })
      .catch(() => setDatabaseStatus('unavailable'))

    getCompanies()
      .then((items) => {
        setCompanies(items)
        if (items.length) setSelectedCompanyId(items[0].id)
      })
      .catch((cause) => setError(cause.message))
  }, [])

  useEffect(() => {
    if (!selectedCompanyId) return

    let active = true
    getCompanyProfile(selectedCompanyId)
      .then((items) => {
        if (active) setProfile(items)
      })
      .catch((cause) => {
        if (active) setError(cause.message)
      })
      .finally(() => {
        if (active) setProfileCompanyId(selectedCompanyId)
      })

    return () => {
      active = false
    }
  }, [selectedCompanyId])

  useEffect(() => {
    if (!selectedCompanyId) return

    let active = true
    getInterviewHistory(selectedCompanyId)
      .then((result) => {
        if (active) setInterviewHistory(result.items)
      })
      .catch((cause) => {
        if (active) setError(cause.message)
      })
      .finally(() => {
        if (active) setHistoryCompanyId(selectedCompanyId)
      })

    return () => {
      active = false
    }
  }, [selectedCompanyId])

  useEffect(() => {
    if (activePage !== 'Interview' || !selectedCompanyId) return

    let active = true
    getInterviewNext(selectedCompanyId)
      .then((result) => {
        if (active) {
          setInterviewData(result)
          setInterviewCompanyId(selectedCompanyId)
          setAnswerDraft('')
        }
      })
      .catch((cause) => {
        if (active) setError(cause.message)
      })

    return () => {
      active = false
    }
  }, [activePage, selectedCompanyId])

  useEffect(() => {
    if (
      !['Signal Stack', 'Sources'].includes(activePage) ||
      !selectedCompanyId
    ) return

    let active = true
    Promise.all([
      getSources(selectedCompanyId),
      getCompetitors(selectedCompanyId),
      getCrawls(selectedCompanyId),
    ])
      .then(([sourceItems, competitorItems, crawlItems]) => {
        if (active) {
          setSources(sourceItems)
          setCompetitors(competitorItems)
          setCrawlRuns(crawlItems)
        }
      })
      .catch((cause) => {
        if (active) setError(cause.message)
      })
      .finally(() => {
        if (active) setSourcesLoading(false)
      })

    return () => {
      active = false
    }
  }, [activePage, selectedCompanyId])

  useEffect(() => {
    if (
      activePage !== 'Intelligence feed' ||
      !selectedCompanyId ||
      feedDateRangeInvalid
    ) return

    let active = true
    Promise.all([
      getDevelopments(selectedCompanyId, feedFilters),
      getAnalysisReviewQueue(selectedCompanyId),
      getCustomerSignals(selectedCompanyId),
      getInternalFindings(selectedCompanyId),
      getCompetitors(selectedCompanyId),
    ])
      .then(([items, reviewItems, signals, findings, competitorItems]) => {
        if (active) {
          setDevelopments(items)
          setReviewQueue(reviewItems)
          setCustomerSignals(signals)
          setInternalFindings(findings)
          setCompetitors(competitorItems)
        }
      })
      .catch((cause) => {
        if (active) setError(cause.message)
      })
      .finally(() => {
        if (active) setFeedLoadedKey(feedKey)
      })

    return () => {
      active = false
    }
  }, [activePage, feedDateRangeInvalid, feedFilters, feedKey, selectedCompanyId])

  useEffect(() => {
    if (
      !['Monday brief', 'Settings'].includes(activePage) ||
      !selectedCompanyId
    ) {
      return
    }
    let active = true
    const requested = [
      getBriefs(selectedCompanyId),
      getSettings(selectedCompanyId),
      getAuditReports(selectedCompanyId),
      getFailures(selectedCompanyId),
    ]
    Promise.all(requested)
      .then(([briefItems, settingsItem, auditItems, failureItems]) => {
        if (!active) return
        setBriefs(briefItems)
        setSettings(settingsItem)
        setAuditReports(auditItems)
        setFailures(failureItems)
        if (briefItems.length) setSelectedBriefId(briefItems[0].id)
      })
      .catch((cause) => {
        if (active) setError(cause.message)
      })
    return () => {
      active = false
    }
  }, [activePage, selectedCompanyId])

  useEffect(() => {
    if (!selectedBriefId) {
      return
    }
    let active = true
    getBriefActions(selectedBriefId)
      .then((items) => {
        if (active) setBriefActions(items)
      })
      .catch((cause) => {
        if (active) setError(cause.message)
      })
    return () => {
      active = false
    }
  }, [selectedBriefId])

  useEffect(() => {
    if (!selectedCompanyId || !['Signal Stack', 'Sources'].includes(activePage)) {
      return
    }
    if (!crawlRuns.some((run) => ['queued', 'running'].includes(run.status))) {
      return
    }

    const timer = window.setInterval(() => {
      getCrawls(selectedCompanyId)
        .then(setCrawlRuns)
        .catch((cause) => setError(cause.message))
    }, 3_000)
    return () => window.clearInterval(timer)
  }, [activePage, crawlRuns, selectedCompanyId])

  async function handleCompanySubmit(event) {
    event.preventDefault()
    setLoading(true)
    setError('')
    setMessage('')

    try {
      const company = await createCompany({
        name: companyName.trim(),
        url: companyUrl.trim(),
      })
      setCompanies((current) => [company, ...current])
      setProfileCompanyId('')
      setHistoryCompanyId('')
      setInterviewCompanyId('')
      setSelectedCompanyId(company.id)
      setCompanyName('')
      setCompanyUrl('')
      setMessage('Company saved. Researching the website and public context…')
      const result = await researchCompany(company.id)
      setProfile(result.profile)
      setMessage(
        `Research complete: ${result.pages_crawled} pages, ${result.search_results} search results, ${result.verified_fields} verified profile fields.`,
      )
      if (result.warnings.length) {
        setError(result.warnings.join(' '))
      }
      setActivePage('Profile')
    } catch (cause) {
      setError(cause.message)
    } finally {
      setLoading(false)
    }
  }

  async function handleProfileSave(field, value) {
    setError('')
    try {
      const updated = await updateProfileField(
        selectedCompanyId,
        field,
        value.trim(),
      )
      setProfile((current) =>
        current.map((item) => (item.field === field ? updated : item)),
      )
      setMessage('Profile updated and marked founder-stated.')
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleInterviewAnswerSave(questionId, answer) {
    setError('')
    try {
      await submitInterviewAnswer({
        question_id: questionId,
        answer,
        skip: false,
      })
      const [items, profileItems] = await Promise.all([
        getInterviewHistory(selectedCompanyId),
        getCompanyProfile(selectedCompanyId),
      ])
      setInterviewHistory(items.items)
      setHistoryCompanyId(selectedCompanyId)
      setProfile(profileItems)
      setMessage('Interview answer updated; profile facts were refreshed.')
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleInterviewAdvance(event, skip = false) {
    if (event) event.preventDefault()
    if (!interviewData?.question_id) return

    setInterviewBusy(true)
    setError('')
    try {
      await submitInterviewAnswer({
        question_id: interviewData.question_id,
        answer: skip ? null : answerDraft.trim(),
        skip,
      })
      const [next, history, profileItems] = await Promise.all([
        getInterviewNext(selectedCompanyId),
        getInterviewHistory(selectedCompanyId),
        getCompanyProfile(selectedCompanyId),
      ])
      setInterviewData(next)
      setInterviewCompanyId(selectedCompanyId)
      setInterviewHistory(history.items)
      setHistoryCompanyId(selectedCompanyId)
      setProfile(profileItems)
      setAnswerDraft('')
      setMessage(
        skip
          ? 'Question skipped.'
          : 'Answer saved and profile facts updated.',
      )
    } catch (cause) {
      setError(cause.message)
    } finally {
      setInterviewBusy(false)
    }
  }

  async function handleDiscoverSources() {
    if (!selectedCompanyId) return
    setDiscoveryBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await discoverSources(selectedCompanyId)
      setSources(result.sources)
      setCompetitors(result.competitors)
      setMessage(
        `Discovered ${result.sources.length} sources and ${result.competitors.length} competitors.`,
      )
      if (result.warnings.length) setError(result.warnings.join(' '))
    } catch (cause) {
      setError(cause.message)
    } finally {
      setDiscoveryBusy(false)
    }
  }

  async function handleSourceStatus(sourceId, status) {
    setError('')
    try {
      const updated = await updateSourceStatus(
        selectedCompanyId,
        sourceId,
        status,
      )
      setSources((current) =>
        current.map((source) => (source.id === sourceId ? updated : source)),
      )
      setMessage(`Source ${status}.`)
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleApproveAll() {
    setError('')
    try {
      const approved = await approveAllSources(selectedCompanyId)
      setSources((current) =>
        current.map((source) => {
          const match = approved.find((item) => item.id === source.id)
          return match ?? source
        }),
      )
      setMessage(`Approved ${approved.length} discovered sources.`)
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleRemoveSource(sourceId) {
    setError('')
    try {
      await removeSource(selectedCompanyId, sourceId)
      setSources((current) =>
        current.filter((source) => source.id !== sourceId),
      )
      setMessage('Source removed.')
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleAddSource(event) {
    event.preventDefault()
    setError('')
    try {
      const added = await addSource(selectedCompanyId, newSource)
      setSources((current) => [added, ...current])
      setNewSource({
        name: '',
        url: '',
        category: 'customers',
        source_type: 'web',
        reason: '',
      })
      setMessage('Source added.')
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleStartCrawl() {
    if (!selectedCompanyId) return
    setCrawlBusy(true)
    setError('')
    try {
      const result = await startCrawl(selectedCompanyId)
      setCrawlRuns((current) => [
        {
          id: result.run_id,
          status: result.status,
          started_at: new Date().toISOString(),
          finished_at: null,
          sources_checked: 0,
          new_docs: 0,
          errors: [],
        },
        ...current,
      ])
      setMessage('Crawl queued. Public approved sources are being checked.')
    } catch (cause) {
      setError(cause.message)
    } finally {
      setCrawlBusy(false)
    }
  }

  async function handleRunAnalysis() {
    if (!selectedCompanyId) return
    setAnalysisBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await runAnalysis(selectedCompanyId)
      const [items, reviewItems, signals] = await Promise.all([
        getDevelopments(selectedCompanyId, feedFilters),
        getAnalysisReviewQueue(selectedCompanyId),
        getCustomerSignals(selectedCompanyId),
      ])
      setDevelopments(items)
      setReviewQueue(reviewItems)
      setCustomerSignals(signals)
      setFeedLoadedKey(feedKey)
      setMessage(
        `Analysis complete: ${result.analyzed} developments ranked, ${result.rejected} analyses rejected by evidence/action checks, and ${result.remaining} documents left for review.`,
      )
      if (result.warnings.length) setError(result.warnings.join(' '))
    } catch (cause) {
      setError(cause.message)
    } finally {
      setAnalysisBusy(false)
    }
  }

  async function handleInternalUpload(event) {
    event.preventDefault()
    if (!selectedCompanyId || !internalFile) return
    const form = event.currentTarget
    setUploadBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await uploadInternalFile(
        selectedCompanyId,
        internalFile,
        isSyntheticUpload,
      )
      setInternalFindings((current) => [...result.findings, ...current])
      setInternalFile(null)
      form.reset()
      setIsSyntheticUpload(false)
      setMessage(
        `Processed ${result.upload.filename}: ${result.findings.length} local findings extracted.${result.upload.is_synthetic ? ' Marked as synthetic.' : ''}`,
      )
    } catch (cause) {
      setError(cause.message)
    } finally {
      setUploadBusy(false)
    }
  }

  async function handleGenerateBrief() {
    if (!selectedCompanyId) return
    setBriefBusy(true)
    setError('')
    setMessage('')
    try {
      const result = await generateBrief(selectedCompanyId)
      setBriefs((current) => [result.brief, ...current])
      setSelectedBriefId(result.brief.id)
      setBriefActions(result.actions)
      setMessage('Executive brief generated and actions saved.')
    } catch (cause) {
      setError(cause.message)
    } finally {
      setBriefBusy(false)
    }
  }

  async function handleSettingsSave(event) {
    event.preventDefault()
    if (!selectedCompanyId || !settings) return
    setSettingsSaving(true)
    setError('')
    setMessage('')
    try {
      const updated = await updateSettings(selectedCompanyId, {
        brief_day: settings.brief_day,
        brief_time: settings.brief_time,
        timezone: settings.timezone,
        monitor_freq_hours: Number(settings.monitor_freq_hours),
        refresh_freq_days: Number(settings.refresh_freq_days),
        audit_enabled: settings.audit_enabled,
      })
      setSettings(updated)
      setMessage('Schedule and monitoring settings saved.')
    } catch (cause) {
      setError(cause.message)
    } finally {
      setSettingsSaving(false)
    }
  }

  async function handleRunAudit() {
    if (!selectedCompanyId) return
    setError('')
    setMessage('')
    try {
      const report = await runAudit(selectedCompanyId)
      setAuditReports((current) => [report, ...current])
      setMessage('Monthly-style source audit generated.')
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleMonthlyJob() {
    if (!selectedCompanyId) return
    setError('')
    setMessage('')
    try {
      const result = await runMonthlyJob(selectedCompanyId)
      setMessage(
        result.status === 'completed'
          ? `Monthly job completed; audit ${result.audit_report_id ?? 'generated'}`
          : `Monthly job recorded a failure: ${result.error ?? 'Unknown error'}`,
      )
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleReassess() {
    if (!selectedCompanyId) return
    setError('')
    setMessage('')
    try {
      const result = await reassessCompany(selectedCompanyId)
      setReassessment(result)
      setMessage('Context reassessment completed.')
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleActionUpdate(actionId, changes) {
    setError('')
    try {
      const updated = await updateBriefAction(actionId, changes)
      setBriefActions((current) =>
        current.map((item) => (item.id === actionId ? updated : item)),
      )
      setMessage('Brief action updated.')
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleWeeklyJob() {
    if (!selectedCompanyId) return
    setError('')
    setMessage('')
    try {
      const result = await runWeeklyJob(selectedCompanyId)
      setMessage(
        result.status === 'completed'
          ? `Weekly job completed${result.brief_id ? `; brief ${result.brief_id} generated` : ''}.`
          : `Weekly job recorded a failure: ${result.error ?? 'Unknown error'}`,
      )
      if (result.status === 'failed') {
        setFailures((current) => [
          {
            id: 'latest-weekly',
            job: 'weekly',
            company_id: selectedCompanyId,
            error: result.error,
            created_at: new Date().toISOString(),
          },
          ...current,
        ])
      }
    } catch (cause) {
      setError(cause.message)
    }
  }

  async function handleScheduleTest() {
    if (!selectedCompanyId) return
    setError('')
    setMessage('')
    try {
      const result = await scheduleTestJob(selectedCompanyId, 2)
      setMessage(`Two-minute scheduler test scheduled for ${new Date(result.run_at).toLocaleString()}.`)
    } catch (cause) {
      setError(cause.message)
    }
  }

  const selectedCompany = companies.find(
    (company) => company.id === selectedCompanyId,
  )

  return (
    <div className="min-h-screen bg-slate-950 text-slate-100 md:flex">
      <aside className="w-full border-b border-slate-800 bg-slate-900 p-5 md:min-h-screen md:w-64 md:border-b-0 md:border-r">
        <div className="mb-8">
          <p className="text-sm font-semibold uppercase tracking-[0.2em] text-cyan-400">
            Signal Stack
          </p>
          <p className="mt-1 text-xs text-slate-500">Company intelligence</p>
        </div>
        <nav
          aria-label="Primary navigation"
          className="grid grid-cols-2 gap-1 md:grid-cols-1"
        >
          {navigation.map((item) => (
            <button
              key={item}
              type="button"
              aria-current={activePage === item ? 'page' : undefined}
              onClick={() => {
                setActivePage(item)
                setError('')
                setMessage('')
              }}
              className={`rounded-lg px-3 py-2 text-left text-sm transition ${
                activePage === item
                  ? 'bg-cyan-950 text-cyan-200'
                  : 'text-slate-400 hover:bg-slate-800 hover:text-slate-100'
              }`}
            >
              {item}
            </button>
          ))}
        </nav>
        <div className="mt-8 space-y-2 border-t border-slate-800 pt-4 text-xs">
          <p className="flex justify-between gap-3 text-slate-400">
            <span>API</span>
            <span>{apiStatus}</span>
          </p>
          <p className="flex justify-between gap-3 text-slate-400">
            <span>Neon + pgvector</span>
            <span>{databaseStatus}</span>
          </p>
        </div>
      </aside>

      <main className="min-w-0 flex-1 p-6 md:p-10">
        <header className="border-b border-slate-800 pb-6">
          <p className="text-sm text-slate-500">
            {selectedCompany?.name ?? 'Workspace'}
          </p>
          <h1 className="mt-1 text-3xl font-semibold">{activePage}</h1>
        </header>

        {message && (
          <p role="status" className="mt-5 rounded-lg bg-emerald-950 p-3 text-sm text-emerald-200">
            {message}
          </p>
        )}
        {error && (
          <p role="alert" className="mt-5 rounded-lg bg-red-950 p-3 text-sm text-red-200">
            {error}
          </p>
        )}

        {activePage === 'Company setup' && (
          <section className="mt-8 max-w-2xl rounded-2xl border border-slate-800 bg-slate-900 p-6">
            <h2 className="text-xl font-medium">Add a company</h2>
            <p className="mt-2 text-sm leading-6 text-slate-400">
              We’ll check the site’s robots.txt, read its public pages, search
              public context, then label each profile fact with its evidence status.
            </p>
            <form className="mt-6 space-y-4" onSubmit={handleCompanySubmit}>
              <label className="block text-sm text-slate-300">
                Company name
                <input
                  required
                  maxLength={255}
                  value={companyName}
                  onChange={(event) => setCompanyName(event.target.value)}
                  className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-slate-100 outline-none focus:border-cyan-600"
                  placeholder="MeetUniversity"
                />
              </label>
              <label className="block text-sm text-slate-300">
                Company website
                <input
                  required
                  type="url"
                  value={companyUrl}
                  onChange={(event) => setCompanyUrl(event.target.value)}
                  className="mt-2 w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 text-slate-100 outline-none focus:border-cyan-600"
                  placeholder="https://www.example.com"
                />
              </label>
              <button
                type="submit"
                disabled={loading}
                className="rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium text-white hover:bg-cyan-600 disabled:cursor-wait disabled:opacity-60"
              >
                {loading ? 'Researching…' : 'Create and research'}
              </button>
            </form>
          </section>
        )}

        {activePage === 'Profile' && (
          <section className="mt-8">
            <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="text-xl font-medium">Company intelligence profile</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Verified facts include a fetched-page quote; unsupported items remain assumptions.
                </p>
              </div>
              <label className="text-sm text-slate-400">
                Company
                <select
                  value={selectedCompanyId}
                  onChange={(event) => {
                    setProfile([])
                    setProfileCompanyId('')
                    setInterviewHistory([])
                    setHistoryCompanyId('')
                    setInterviewCompanyId('')
                    setSelectedCompanyId(event.target.value)
                  }}
                  className="ml-3 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                >
                  <option value="">Select a company</option>
                  {companies.map((company) => (
                    <option key={company.id} value={company.id}>
                      {company.name}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            {profileLoading && <p className="text-sm text-slate-400">Loading profile…</p>}
            {!selectedCompanyId && (
              <p className="rounded-xl border border-slate-800 p-5 text-slate-400">
                Add a company first to create its profile.
              </p>
            )}
            {selectedCompanyId && !profileLoading && profile.length === 0 && (
              <p className="rounded-xl border border-slate-800 p-5 text-slate-400">
                No profile yet. Add or select a company, then run its research.
              </p>
            )}
            {profile.length > 0 && (
              <div className="overflow-x-auto rounded-xl border border-slate-800">
                <table className="w-full min-w-[760px] border-collapse text-left">
                  <thead className="bg-slate-900 text-xs uppercase tracking-wide text-slate-400">
                    <tr>
                      <th scope="col" className="px-4 py-3">Profile field</th>
                      <th scope="col" className="px-4 py-3">Value</th>
                      <th scope="col" className="px-4 py-3">Status & evidence</th>
                      <th scope="col" className="px-4 py-3">Edit</th>
                    </tr>
                  </thead>
                  <tbody>
                    {profile.map((field) => (
                      <ProfileEditor
                        key={`${field.id}-${field.updated_at}`}
                        field={field}
                        onSave={handleProfileSave}
                      />
                    ))}
                  </tbody>
                </table>
              </div>
            )}
            <section className="mt-10">
              <h2 className="text-xl font-medium">Interview answers</h2>
              <p className="mt-1 text-sm text-slate-400">
                Review or edit earlier founder answers. Saved facts are marked founder-stated.
              </p>
              {historyLoading && (
                <p className="mt-4 text-sm text-slate-400">Loading interview history…</p>
              )}
              {!historyLoading && interviewHistory.length === 0 && (
                <p className="mt-4 rounded-xl border border-slate-800 p-5 text-slate-400">
                  No interview answers yet.
                </p>
              )}
              {!historyLoading && interviewHistory.length > 0 && (
                <div className="mt-4 grid gap-4 lg:grid-cols-2">
                  {interviewHistory.map((item) => (
                    <InterviewAnswerEditor
                      key={`${item.id}-${item.answer ?? 'skipped'}`}
                      item={item}
                      onSave={handleInterviewAnswerSave}
                    />
                  ))}
                </div>
              )}
            </section>
          </section>
        )}

        {activePage === 'Interview' && (
          <section className="mt-8 mx-auto max-w-3xl">
            {!selectedCompanyId && (
              <p className="rounded-xl border border-slate-800 p-5 text-slate-400">
                Add or select a company before starting its interview.
              </p>
            )}
            {interviewLoading && (
              <p className="text-sm text-slate-400">Preparing the next question…</p>
            )}
            {!interviewLoading && interviewData && (
              <>
                <div className="mb-6 rounded-xl border border-slate-800 bg-slate-900 p-5">
                  <div className="flex items-center justify-between gap-4 text-sm">
                    <span className="font-medium">Core interview progress</span>
                    <span className="text-slate-400">
                      {interviewData.core_completed}/{interviewData.core_total}
                    </span>
                  </div>
                  <div
                    className="mt-3 h-2 overflow-hidden rounded-full bg-slate-800"
                    role="progressbar"
                    aria-label="Core interview progress"
                    aria-valuemin={0}
                    aria-valuemax={interviewData.core_total}
                    aria-valuenow={interviewData.core_completed}
                  >
                    <div
                      className="h-full rounded-full bg-cyan-500 transition-all"
                      style={{
                        width: `${(interviewData.core_completed / interviewData.core_total) * 100}%`,
                      }}
                    />
                  </div>
                </div>

                <div className="space-y-5">
                  {interviewData.history
                    .filter((item) => item.id !== interviewData.question_id)
                    .map((item) => (
                      <article key={item.id} className="space-y-3">
                        <div className="ml-auto max-w-[90%] rounded-2xl rounded-br-sm bg-cyan-950 p-4">
                          <div className="mb-2 flex flex-wrap items-center gap-2 text-xs text-cyan-200">
                            <span>{topicLabels[item.topic] ?? item.topic}</span>
                            {item.is_followup && <span>· Follow-up</span>}
                          </div>
                          <p className="text-sm leading-6">{item.question}</p>
                          {item.why_asking && (
                            <p className="mt-2 text-xs leading-5 text-cyan-200/70">
                              Why it matters: {item.why_asking}
                            </p>
                          )}
                        </div>
                        {item.skipped ? (
                          <p className="max-w-[90%] rounded-2xl rounded-bl-sm border border-slate-800 p-4 text-sm text-slate-400">
                            Answer skipped
                          </p>
                        ) : item.answer ? (
                          <p className="max-w-[90%] rounded-2xl rounded-bl-sm border border-slate-800 bg-slate-900 p-4 text-sm leading-6">
                            {item.answer}
                          </p>
                        ) : null}
                      </article>
                    ))}
                </div>

                {interviewData.complete ? (
                  <p className="mt-6 rounded-xl border border-emerald-900 bg-emerald-950/50 p-5 text-emerald-200">
                    The 10 core interview questions are complete. You can review or edit answers on the Profile page.
                  </p>
                ) : interviewData.question ? (
                  <form
                    className="mt-6 rounded-2xl border border-cyan-900 bg-slate-900 p-5"
                    onSubmit={handleInterviewAdvance}
                  >
                    <div className="mb-3 flex flex-wrap items-center gap-2 text-sm text-cyan-200">
                      <span>
                        {topicLabels[interviewData.topic] ?? interviewData.topic}
                      </span>
                      {interviewData.is_followup && (
                        <span className="rounded-full bg-cyan-950 px-2.5 py-1 text-xs">
                          Follow-up
                        </span>
                      )}
                    </div>
                    <h2 className="text-lg font-medium leading-7">
                      {interviewData.question}
                    </h2>
                    {interviewData.why_asking && (
                      <p className="mt-2 text-sm leading-6 text-slate-400">
                        Why we’re asking: {interviewData.why_asking}
                      </p>
                    )}
                    <label className="mt-5 block text-sm text-slate-300">
                      Your answer
                      <textarea
                        required
                        value={answerDraft}
                        onChange={(event) => setAnswerDraft(event.target.value)}
                        className="mt-2 min-h-32 w-full resize-y rounded-xl border border-slate-700 bg-slate-950 p-3 leading-6 outline-none focus:border-cyan-600"
                        placeholder="Share concrete details, examples, or estimates. You can skip if you are unsure."
                      />
                    </label>
                    <div className="mt-4 flex flex-wrap gap-3">
                      <button
                        type="submit"
                        disabled={interviewBusy || !answerDraft.trim()}
                        className="rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium hover:bg-cyan-600 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        {interviewBusy ? 'Saving…' : 'Save answer'}
                      </button>
                      <button
                        type="button"
                        disabled={interviewBusy}
                        onClick={() => handleInterviewAdvance(null, true)}
                        className="rounded-lg border border-slate-700 px-4 py-2.5 text-sm text-slate-300 hover:bg-slate-800 disabled:cursor-not-allowed disabled:opacity-50"
                      >
                        Skip question
                      </button>
                    </div>
                  </form>
                ) : (
                  <p role="status" className="mt-6 rounded-xl border border-amber-900 p-5 text-amber-200">
                    The interview could not prepare another question. Check the error above and retry by reopening this page.
                  </p>
                )}
              </>
            )}
          </section>
        )}

        {activePage === 'Overview' && (
          <section className="mt-8 grid gap-4 md:grid-cols-2">
            <article className="rounded-2xl border border-slate-800 bg-slate-900 p-6">
              <h2 className="text-lg font-medium">Configured companies</h2>
              <p className="mt-2 text-3xl font-semibold">{companies.length}</p>
            </article>
            <article className="rounded-2xl border border-slate-800 bg-slate-900 p-6">
              <h2 className="text-lg font-medium">Current milestone</h2>
              <p className="mt-2 text-sm leading-6 text-slate-400">
                Company setup, evidence-aware research, and editable profiles.
              </p>
            </article>
          </section>
        )}

        {activePage === 'Signal Stack' && (
          <section className="mt-8 space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-xl font-medium">Dynamic intelligence stack</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Sources are discovered from the company context, interview answers, and public search results.
                </p>
              </div>
              <button
                type="button"
                disabled={discoveryBusy || !selectedCompanyId}
                onClick={handleDiscoverSources}
                className="rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium hover:bg-cyan-600 disabled:opacity-50"
              >
                {discoveryBusy ? 'Discovering…' : 'Discover sources'}
              </button>
            </div>
            {!selectedCompanyId && (
              <p className="rounded-xl border border-slate-800 p-5 text-slate-400">
                Select or create a company first.
              </p>
            )}
            {sourcesLoading && (
              <p className="text-sm text-slate-400">Loading intelligence stack…</p>
            )}
            <div className="flex flex-wrap gap-2">
              {['all', 'customers', 'competitors', 'market', 'internal'].map((category) => (
                <button
                  key={category}
                  type="button"
                  onClick={() => setSourceCategory(category)}
                  className={`rounded-full px-3 py-1.5 text-sm ${
                    sourceCategory === category
                      ? 'bg-cyan-950 text-cyan-200'
                      : 'border border-slate-800 text-slate-400'
                  }`}
                >
                  {category === 'all'
                    ? 'All'
                    : category.charAt(0).toUpperCase() + category.slice(1)}
                </button>
              ))}
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              {sources
                .filter(
                  (source) =>
                    sourceCategory === 'all' ||
                    source.category === sourceCategory,
                )
                .map((source) => (
                  <article
                    key={source.id}
                    className="rounded-xl border border-slate-800 bg-slate-900 p-5"
                  >
                    <div className="flex items-start justify-between gap-3">
                      <div>
                        <p className="text-xs uppercase tracking-wide text-cyan-400">
                          {source.category} · {source.source_type}
                        </p>
                        <h3 className="mt-1 font-medium">{source.name}</h3>
                      </div>
                      <span className="rounded-full bg-slate-800 px-2.5 py-1 text-xs text-slate-300">
                        {source.status}
                      </span>
                    </div>
                    <p className="mt-3 text-sm leading-6 text-slate-400">
                      {source.reason}
                    </p>
                    <a
                      href={source.url}
                      target="_blank"
                      rel="noreferrer"
                      className="mt-3 block truncate text-sm text-cyan-300 underline underline-offset-4"
                    >
                      {source.url}
                    </a>
                    <div className="mt-4 grid grid-cols-3 gap-2 text-xs text-slate-400">
                      <span>Specific {Math.round((source.s_specific ?? 0) * 100)}%</span>
                      <span>Recent {Math.round((source.s_recent ?? 0) * 100)}%</span>
                      <span>Credible {Math.round((source.s_credible ?? 0) * 100)}%</span>
                    </div>
                  </article>
                ))}
            </div>
            {competitors.length > 0 && (
              <div>
                <h2 className="text-xl font-medium">Discovered competitors</h2>
                <div className="mt-4 grid gap-4 lg:grid-cols-2">
                  {competitors.map((competitor) => (
                    <article
                      key={competitor.id}
                      className="rounded-xl border border-slate-800 p-5"
                    >
                      <p className="text-xs uppercase text-violet-300">
                        {competitor.kind}
                      </p>
                      <h3 className="mt-1 font-medium">{competitor.name}</h3>
                      <p className="mt-2 text-sm leading-6 text-slate-400">
                        {competitor.why_relevant}
                      </p>
                      <a
                        href={competitor.url}
                        target="_blank"
                        rel="noreferrer"
                        className="mt-3 block text-sm text-cyan-300 underline"
                      >
                        {competitor.url}
                      </a>
                    </article>
                  ))}
                </div>
              </div>
            )}
          </section>
        )}

        {activePage === 'Sources' && (
          <section className="mt-8 space-y-6">
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div>
                <h2 className="text-xl font-medium">Source Manager</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Approve, reject, remove, or manually add public sources.
                </p>
              </div>
              <button
                type="button"
                disabled={discoveryBusy || !selectedCompanyId}
                onClick={handleApproveAll}
                className="rounded-lg border border-cyan-800 px-4 py-2.5 text-sm text-cyan-200 hover:bg-cyan-950 disabled:opacity-50"
              >
                Approve all recommended
              </button>
              <button
                type="button"
                disabled={crawlBusy || !selectedCompanyId}
                onClick={handleStartCrawl}
                className="rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium hover:bg-cyan-600 disabled:opacity-50"
              >
                {crawlBusy ? 'Starting…' : 'Crawl approved sources'}
              </button>
            </div>

            <section className="rounded-xl border border-slate-800 bg-slate-900 p-5">
              <h3 className="font-medium">Crawl history</h3>
              {crawlRuns.length === 0 ? (
                <p className="mt-2 text-sm text-slate-400">No crawl runs yet.</p>
              ) : (
                <div className="mt-3 space-y-3">
                  {crawlRuns.slice(0, 5).map((run) => (
                    <article
                      key={run.id}
                      className="flex flex-wrap items-center justify-between gap-3 border-t border-slate-800 pt-3 text-sm"
                    >
                      <div>
                        <p className="font-medium">
                          {run.status} · {run.sources_checked} sources checked
                        </p>
                        <p className="text-xs text-slate-500">
                          {new Date(run.started_at).toLocaleString()}
                        </p>
                      </div>
                      <p className="text-slate-400">
                        {run.new_docs} new documents · {run.errors?.length ?? 0} issues
                      </p>
                    </article>
                  ))}
                </div>
              )}
            </section>

            <form
              className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900 p-5 md:grid-cols-2"
              onSubmit={handleAddSource}
            >
              <input
                required
                value={newSource.name}
                onChange={(event) =>
                  setNewSource((current) => ({ ...current, name: event.target.value }))
                }
                placeholder="Source name"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5"
              />
              <input
                required
                type="url"
                value={newSource.url}
                onChange={(event) =>
                  setNewSource((current) => ({ ...current, url: event.target.value }))
                }
                placeholder="https://source.example"
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5"
              />
              <select
                value={newSource.category}
                onChange={(event) =>
                  setNewSource((current) => ({ ...current, category: event.target.value }))
                }
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5"
              >
                <option value="customers">Customers</option>
                <option value="competitors">Competitors</option>
                <option value="market">Market</option>
                <option value="internal">Internal</option>
              </select>
              <select
                value={newSource.source_type}
                onChange={(event) =>
                  setNewSource((current) => ({ ...current, source_type: event.target.value }))
                }
                className="rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5"
              >
                <option value="web">Web</option>
                <option value="rss">RSS</option>
                <option value="reddit">Reddit</option>
                <option value="hn">Hacker News</option>
                <option value="news_query">News query</option>
                <option value="upload">Upload</option>
              </select>
              <textarea
                required
                value={newSource.reason}
                onChange={(event) =>
                  setNewSource((current) => ({ ...current, reason: event.target.value }))
                }
                placeholder="Why this source is relevant"
                className="min-h-20 rounded-lg border border-slate-700 bg-slate-950 px-3 py-2.5 md:col-span-2"
              />
              <button
                type="submit"
                disabled={!selectedCompanyId}
                className="rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium md:col-span-2 disabled:opacity-50"
              >
                Add source
              </button>
            </form>

            {sourcesLoading ? (
              <p className="text-sm text-slate-400">Loading sources…</p>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-slate-800">
                <table className="w-full min-w-[860px] text-left text-sm">
                  <thead className="bg-slate-900 text-xs uppercase text-slate-400">
                    <tr>
                      <th className="px-4 py-3">Source</th>
                      <th className="px-4 py-3">Status / health</th>
                      <th className="px-4 py-3">Reason</th>
                      <th className="px-4 py-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {sources.map((source) => (
                      <tr key={source.id} className="border-t border-slate-800 align-top">
                        <td className="px-4 py-4">
                          <p className="font-medium">{source.name}</p>
                          <p className="mt-1 text-xs text-slate-500">
                            {source.category} · {source.source_type}
                          </p>
                          <a
                            href={source.url}
                            target="_blank"
                            rel="noreferrer"
                            className="mt-2 block max-w-xs truncate text-cyan-300 underline"
                          >
                            {source.url}
                          </a>
                        </td>
                        <td className="px-4 py-4 text-slate-400">
                          <p>{source.status}</p>
                          <p className="mt-1 text-xs">
                            Failures: {source.fail_count}
                          </p>
                          <p className="mt-1 text-xs">
                            Robots: {source.robots_ok == null ? 'Not checked' : source.robots_ok ? 'Allowed' : 'Blocked'}
                          </p>
                        </td>
                        <td className="max-w-md px-4 py-4 text-slate-400">
                          {source.reason}
                        </td>
                        <td className="px-4 py-4">
                          <div className="flex flex-wrap gap-2">
                            <button
                              type="button"
                              onClick={() => handleSourceStatus(source.id, 'approved')}
                              className="rounded border border-emerald-800 px-2 py-1 text-xs text-emerald-300"
                            >
                              Approve
                            </button>
                            <button
                              type="button"
                              onClick={() => handleSourceStatus(source.id, 'rejected')}
                              className="rounded border border-amber-800 px-2 py-1 text-xs text-amber-300"
                            >
                              Reject
                            </button>
                            <button
                              type="button"
                              onClick={() => handleRemoveSource(source.id)}
                              className="rounded border border-red-900 px-2 py-1 text-xs text-red-300"
                            >
                              Remove
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                    {sources.length === 0 && (
                      <tr>
                        <td colSpan={4} className="px-4 py-8 text-center text-slate-400">
                          No sources yet. Discover or add a source.
                        </td>
                      </tr>
                    )}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        )}

        {activePage === 'Intelligence feed' && (
          <section className="mt-8 space-y-8">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="text-xl font-medium">Ranked intelligence feed</h2>
                <p className="mt-1 max-w-3xl text-sm leading-6 text-slate-400">
                  Public-source developments are evidence-checked and ranked.
                  Uncertain or rejected items remain visible in the review queue.
                </p>
              </div>
              <div className="flex flex-wrap items-end gap-3">
                <label className="text-sm text-slate-400">
                  Company
                  <select
                    value={selectedCompanyId}
                    onChange={(event) => setSelectedCompanyId(event.target.value)}
                    className="mt-1 block rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                  >
                    <option value="">Select a company</option>
                    {companies.map((company) => (
                      <option key={company.id} value={company.id}>
                        {company.name}
                      </option>
                    ))}
                  </select>
                </label>
                <button
                  type="button"
                  disabled={!selectedCompanyId || analysisBusy}
                  onClick={handleRunAnalysis}
                  className="rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium hover:bg-cyan-600 disabled:opacity-50"
                >
                  {analysisBusy ? 'Analyzing…' : 'Analyze crawled documents'}
                </button>
              </div>
            </div>

            <div className="grid gap-3 rounded-xl border border-slate-800 bg-slate-900 p-4 sm:grid-cols-2 lg:grid-cols-4">
              <label className="text-xs text-slate-400">
                Category
                <select
                  value={feedFilters.category}
                  onChange={(event) =>
                    setFeedFilters((current) => ({ ...current, category: event.target.value }))
                  }
                  className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                >
                  <option value="">All categories</option>
                  <option value="customers">Customers</option>
                  <option value="competitors">Competitors</option>
                  <option value="market">Market</option>
                  <option value="internal">Internal</option>
                </select>
              </label>
              <label className="text-xs text-slate-400">
                Competitor
                <select
                  value={feedFilters.competitor_id}
                  onChange={(event) =>
                    setFeedFilters((current) => ({ ...current, competitor_id: event.target.value }))
                  }
                  className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                >
                  <option value="">All competitors</option>
                  {competitors.map((competitor) => (
                    <option key={competitor.id} value={competitor.id}>
                      {competitor.name}
                    </option>
                  ))}
                </select>
              </label>
              <label className="text-xs text-slate-400">
                From
                <input
                  type="date"
                  value={feedFilters.date_from}
                  max={feedFilters.date_to || undefined}
                  aria-invalid={feedDateRangeInvalid}
                  onChange={(event) =>
                    setFeedFilters((current) => ({ ...current, date_from: event.target.value }))
                  }
                  className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                />
              </label>
              <label className="text-xs text-slate-400">
                To
                <input
                  type="date"
                  value={feedFilters.date_to}
                  min={feedFilters.date_from || undefined}
                  aria-invalid={feedDateRangeInvalid}
                  onChange={(event) =>
                    setFeedFilters((current) => ({ ...current, date_to: event.target.value }))
                  }
                  className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                />
              </label>
              <label className="text-xs text-slate-400">
                Minimum relevance
                <select
                  value={feedFilters.min_relevance}
                  onChange={(event) =>
                    setFeedFilters((current) => ({ ...current, min_relevance: event.target.value }))
                  }
                  className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                >
                  <option value="">Any relevance</option>
                  <option value="0.25">25%+</option>
                  <option value="0.5">50%+</option>
                  <option value="0.75">75%+</option>
                </select>
              </label>
              <label className="text-xs text-slate-400">
                Minimum impact
                <select
                  value={feedFilters.min_impact}
                  onChange={(event) =>
                    setFeedFilters((current) => ({ ...current, min_impact: event.target.value }))
                  }
                  className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                >
                  <option value="">Any impact</option>
                  <option value="0.25">25%+</option>
                  <option value="0.5">50%+</option>
                  <option value="0.75">75%+</option>
                </select>
              </label>
              <label className="text-xs text-slate-400">
                Verification
                <select
                  value={feedFilters.verified_status}
                  onChange={(event) =>
                    setFeedFilters((current) => ({ ...current, verified_status: event.target.value }))
                  }
                  className="mt-1 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 text-sm text-slate-100"
                >
                  <option value="">All evidence statuses</option>
                  <option value="verified">Official source</option>
                  <option value="single_source">Single source</option>
                </select>
              </label>
            </div>

            {feedDateRangeInvalid && (
              <p role="alert" className="rounded-lg border border-amber-900 bg-amber-950/50 p-3 text-sm text-amber-200">
                “From” date must be on or before “To” date. Correct the range to load results.
              </p>
            )}
            {!selectedCompanyId && (
              <p className="rounded-xl border border-slate-800 p-5 text-slate-400">
                Select a company to load its intelligence.
              </p>
            )}
            {feedLoading && (
              <p className="text-sm text-slate-400">Loading feed and evidence…</p>
            )}
            {selectedCompanyId && !feedDateRangeInvalid && !feedLoading && developments.length === 0 && (
              <p className="rounded-xl border border-slate-800 p-5 text-slate-400">
                No analyzed developments match these filters. Crawl public sources, then run analysis.
              </p>
            )}
            <div className="grid gap-4 xl:grid-cols-2">
              {developments.map((item) => (
                <article
                  key={item.id}
                  className="rounded-xl border border-slate-800 bg-slate-900 p-5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex flex-wrap items-center gap-2 text-xs uppercase tracking-wide">
                      <span className="text-cyan-300">{item.category}</span>
                      <span className="text-slate-600">·</span>
                      <span className={item.verified_status === 'verified' ? 'text-emerald-300' : 'text-amber-300'}>
                        {item.verified_status === 'verified' ? 'Official source' : 'Single source'}
                      </span>
                      {item.competitor_name && (
                        <>
                          <span className="text-slate-600">·</span>
                          <span className="text-violet-300">{item.competitor_name}</span>
                        </>
                      )}
                    </div>
                    <span className="rounded-full bg-cyan-950 px-3 py-1 text-sm font-semibold text-cyan-200">
                      Rank {Math.round(item.final_score * 100)}
                    </span>
                  </div>
                  <h3 className="mt-3 text-lg font-medium leading-7">
                    {item.title || item.what_happened}
                  </h3>
                  <p className="mt-2 text-sm leading-6 text-slate-300">
                    {item.what_happened}
                  </p>
                  <p className="mt-3 text-sm leading-6 text-slate-400">
                    {item.why_it_matters}
                  </p>
                  <a
                    href={item.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="mt-3 block break-all text-sm text-cyan-300 underline underline-offset-4"
                  >
                    Open source
                  </a>
                  <div className="mt-4 flex flex-wrap gap-x-4 gap-y-2 text-xs text-slate-400">
                    <span>{item.event_date || item.published_at ? new Date(item.event_date || item.published_at).toLocaleDateString() : 'Source date not provided'}</span>
                    <span>Impact: {Math.round(item.impact_score * 100)}%</span>
                    <span>Urgency: {Math.round(item.urgency_score * 100)}%</span>
                    <span>Reliability: {Math.round(item.source_reliability * 100)}%</span>
                  </div>
                  <details className="mt-4 rounded-lg border border-slate-800 bg-slate-950 p-4">
                    <summary className="cursor-pointer text-sm font-medium text-slate-300">
                      Evidence and scoring details
                    </summary>
                    <blockquote className="mt-3 border-l-2 border-cyan-700 pl-3 text-sm italic leading-6 text-slate-300">
                      {item.evidence_snippet}
                    </blockquote>
                    <p className="mt-3 text-xs leading-5 text-slate-400">
                      Verification: {item.verification_reason}
                    </p>
                    <p className="mt-3 text-xs leading-5 text-slate-400">
                      Score explanation: {item.score_explanation}
                    </p>
                    <div className="mt-3 grid grid-cols-2 gap-2 text-xs text-slate-400">
                      <span>Evidence strength: {Math.round(item.evidence_strength * 100)}%</span>
                      <span>Strategic relevance: {Math.round(item.strategic_relevance * 100)}%</span>
                      <span>Recency: {Math.round(item.recency_score * 100)}%</span>
                      <span>Novelty: {Math.round(item.novelty_score * 100)}%</span>
                      <span>Triage: {item.triage_status} ({Math.round((item.triage_score ?? 0) * 100)}%)</span>
                    </div>
                    <p className="mt-3 text-sm leading-6 text-slate-300">
                      Suggested action: {item.suggested_action}
                    </p>
                  </details>
                </article>
              ))}
            </div>

            <section className="space-y-4">
              <div>
                <h2 className="text-xl font-medium">Customer problem signals</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Repeated public customer problems with verbatim source quotes.
                </p>
              </div>
              {customerSignals.length === 0 ? (
                <p className="rounded-xl border border-slate-800 p-5 text-sm text-slate-400">
                  No repeated customer-problem themes found in crawled customer sources.
                </p>
              ) : (
                <div className="grid gap-4 lg:grid-cols-2">
                  {customerSignals.map((signal) => (
                    <article key={signal.id} className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                      <div className="flex items-start justify-between gap-3">
                        <h3 className="font-medium">{signal.theme}</h3>
                        <span className="rounded-full bg-slate-800 px-2.5 py-1 text-xs text-slate-300">
                          {signal.frequency} mention{signal.frequency === 1 ? '' : 's'}
                        </span>
                      </div>
                      <div className="mt-3 space-y-2">
                        {signal.quotes.slice(0, 3).map((quote, index) => (
                          <blockquote key={`${signal.id}-${index}`} className="border-l-2 border-violet-700 pl-3 text-sm italic leading-6 text-slate-400">
                            {quote}
                          </blockquote>
                        ))}
                      </div>
                      <div className="mt-3 space-y-1">
                        {signal.source_urls.map((url) => (
                          <a key={url} href={url} target="_blank" rel="noreferrer" className="block truncate text-xs text-cyan-300 underline">
                            {url}
                          </a>
                        ))}
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>

            <section className="space-y-4">
              <div>
                <h2 className="text-xl font-medium">Internal intelligence</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Uploads are extracted and grouped locally; raw internal documents are not sent to the configured LLM.
                </p>
              </div>
              <form
                onSubmit={handleInternalUpload}
                className="grid gap-4 rounded-xl border border-slate-800 bg-slate-900 p-5 md:grid-cols-2"
              >
                <label className="text-sm text-slate-300 md:col-span-2">
                  Internal PDF, CSV, XLSX, TXT, or Markdown
                  <input
                    required
                    type="file"
                    accept=".pdf,.csv,.xlsx,.txt,.md"
                    onChange={(event) => setInternalFile(event.target.files?.[0] ?? null)}
                    className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-950 p-2 text-sm text-slate-300"
                  />
                </label>
                <label className="flex items-center gap-2 text-sm text-slate-400 md:col-span-2">
                  <input
                    type="checkbox"
                    checked={isSyntheticUpload}
                    onChange={(event) => setIsSyntheticUpload(event.target.checked)}
                    className="accent-cyan-600"
                  />
                  This is a clearly labelled synthetic demo file
                </label>
                <button
                  type="submit"
                  disabled={!selectedCompanyId || !internalFile || uploadBusy}
                  className="w-fit rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium hover:bg-cyan-600 disabled:opacity-50"
                >
                  {uploadBusy ? 'Extracting locally…' : 'Upload and extract'}
                </button>
              </form>
              {internalFindings.length === 0 ? (
                <p className="rounded-xl border border-slate-800 p-5 text-sm text-slate-400">
                  No internal findings yet. Uploaded content is not classified as external news.
                </p>
              ) : (
                <div className="grid gap-4 lg:grid-cols-2">
                  {internalFindings.map((finding) => (
                    <article key={finding.id} className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                      <div className="flex flex-wrap items-center gap-2 text-xs">
                        <span className="uppercase tracking-wide text-cyan-300">{finding.kind.replace('_', ' ')}</span>
                        <span className="text-slate-500">{finding.filename}</span>
                        {finding.is_synthetic && (
                          <span className="rounded-full bg-amber-950 px-2 py-1 text-amber-300">Synthetic demo data</span>
                        )}
                      </div>
                      <p className="mt-2 font-medium">{finding.text}</p>
                      <p className="mt-2 text-xs text-slate-400">Frequency: {finding.frequency}</p>
                      <div className="mt-3 space-y-2">
                        {finding.quotes.slice(0, 3).map((quote, index) => (
                          <blockquote key={`${finding.id}-${index}`} className="border-l-2 border-violet-700 pl-3 text-sm italic leading-6 text-slate-400">
                            {quote}
                          </blockquote>
                        ))}
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </section>

            <section className="space-y-4">
              <div>
                <h2 className="text-xl font-medium">Needs review</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Items without an accepted evidence-backed analysis are retained here, not silently discarded.
                </p>
              </div>
              {reviewQueue.length === 0 ? (
                <p className="rounded-xl border border-slate-800 p-5 text-sm text-slate-400">
                  No unresolved public documents.
                </p>
              ) : (
                <div className="space-y-3">
                  {reviewQueue.map((item) => (
                    <article key={item.id} className="rounded-xl border border-amber-900/70 bg-slate-900 p-4">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <p className="font-medium">{item.title || 'Untitled public document'}</p>
                        <span className="text-xs text-amber-300">
                          {item.triage_status} · {Math.round((item.triage_score ?? 0) * 100)}%
                        </span>
                      </div>
                      <p className="mt-2 text-sm text-slate-400">{item.triage_reason}</p>
                      <a href={item.url} target="_blank" rel="noreferrer" className="mt-2 block break-all text-xs text-cyan-300 underline">
                        {item.url}
                      </a>
                    </article>
                  ))}
                </div>
              )}
            </section>
          </section>
        )}

        {activePage === 'Monday brief' && (
          <section className="mt-8 space-y-8">
            <div className="flex flex-wrap items-end justify-between gap-4">
              <div>
                <h2 className="text-xl font-medium">Executive brief</h2>
                <p className="mt-1 text-sm text-slate-400">
                  Evidence-backed facts, interpretations, limitations, and tracked actions.
                </p>
              </div>
              <button
                type="button"
                disabled={!selectedCompanyId || briefBusy}
                onClick={handleGenerateBrief}
                className="rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium hover:bg-cyan-600 disabled:opacity-50"
              >
                {briefBusy ? 'Generating…' : 'Generate now'}
              </button>
            </div>

            {briefs.length > 0 && (
              <label className="block max-w-md text-sm text-slate-400">
                Brief history
                <select
                  value={selectedBriefId}
                  onChange={(event) => setSelectedBriefId(event.target.value)}
                  className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2 text-slate-100"
                >
                  {briefs.map((brief) => (
                    <option key={brief.id} value={brief.id}>
                      {brief.created_at ? new Date(brief.created_at).toLocaleString() : brief.id}
                    </option>
                  ))}
                </select>
              </label>
            )}

            {briefs.length === 0 ? (
              <p className="rounded-xl border border-slate-800 p-5 text-sm text-slate-400">
                No brief exists yet. Generate one from the currently ranked evidence.
              </p>
            ) : (
              <article className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_340px]">
                <section
                  className="overflow-auto rounded-xl border border-slate-800 bg-white p-6 text-slate-800"
                  aria-label="Rendered brief"
                  dangerouslySetInnerHTML={{
                    __html:
                      briefs.find((brief) => brief.id === selectedBriefId)?.html ||
                      '',
                  }}
                />
                <aside className="space-y-4">
                  <div className="rounded-xl border border-slate-800 bg-slate-900 p-5">
                    <h3 className="font-medium">Brief actions</h3>
                    {briefActions.length === 0 ? (
                      <p className="mt-2 text-sm text-slate-400">
                        No actions are available until ranked developments exist.
                      </p>
                    ) : (
                      <div className="mt-3 space-y-3">
                        {briefActions.map((action) => (
                          <article key={action.id} className="rounded-lg border border-slate-800 p-3">
                            <p className="text-sm leading-6">{action.action}</p>
                            <label className="mt-3 block text-xs text-slate-400">
                              Owner
                              <input
                                value={action.owner ?? ''}
                                onChange={(event) =>
                                  setBriefActions((current) =>
                                    current.map((item) =>
                                      item.id === action.id
                                        ? { ...item, owner: event.target.value }
                                        : item,
                                    ),
                                  )
                                }
                                onBlur={(event) =>
                                  handleActionUpdate(action.id, { owner: event.target.value })
                                }
                                className="mt-1 w-full rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-slate-100"
                              />
                            </label>
                            <div className="mt-3 grid grid-cols-2 gap-2">
                              <select
                                value={action.priority}
                                onChange={(event) =>
                                  handleActionUpdate(action.id, { priority: event.target.value })
                                }
                                className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs"
                              >
                                <option value="high">High</option>
                                <option value="medium">Medium</option>
                                <option value="low">Low</option>
                              </select>
                              <select
                                value={action.status}
                                onChange={(event) =>
                                  handleActionUpdate(action.id, { status: event.target.value })
                                }
                                className="rounded border border-slate-700 bg-slate-950 px-2 py-1.5 text-xs"
                              >
                                <option value="open">Open</option>
                                <option value="in_progress">In progress</option>
                                <option value="done">Done</option>
                              </select>
                            </div>
                          </article>
                        ))}
                      </div>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-2">
                    {(() => {
                      const selected = briefs.find((brief) => brief.id === selectedBriefId)
                      if (!selected) return null
                      return (
                        <>
                          <button
                            type="button"
                            onClick={() => {
                              const blob = new Blob([selected.markdown], { type: 'text/markdown' })
                              const link = document.createElement('a')
                              link.href = URL.createObjectURL(blob)
                              link.download = `signal-stack-brief-${selected.id}.md`
                              link.click()
                              URL.revokeObjectURL(link.href)
                            }}
                            className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300"
                          >
                            Export .md
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              const blob = new Blob([selected.html], { type: 'text/html' })
                              const link = document.createElement('a')
                              link.href = URL.createObjectURL(blob)
                              link.download = `signal-stack-brief-${selected.id}.html`
                              link.click()
                              URL.revokeObjectURL(link.href)
                            }}
                            className="rounded-lg border border-slate-700 px-3 py-2 text-xs text-slate-300"
                          >
                            Export .html
                          </button>
                        </>
                      )
                    })()}
                  </div>
                </aside>
              </article>
            )}
          </section>
        )}

        {activePage === 'Settings' && (
          <section className="mt-8 space-y-8">
            <div>
              <h2 className="text-xl font-medium">Schedule and monitoring</h2>
              <p className="mt-1 text-sm text-slate-400">
                Configure recurring work and run manual or test jobs.
              </p>
            </div>
            {settings ? (
              <form
                onSubmit={handleSettingsSave}
                className="grid max-w-3xl gap-4 rounded-xl border border-slate-800 bg-slate-900 p-5 md:grid-cols-2"
              >
                <label className="text-sm text-slate-300">
                  Brief day
                  <select
                    value={settings.brief_day}
                    onChange={(event) =>
                      setSettings((current) => ({ ...current, brief_day: event.target.value }))
                    }
                    className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                  >
                    {['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun'].map((day) => (
                      <option key={day} value={day}>{day}</option>
                    ))}
                  </select>
                </label>
                <label className="text-sm text-slate-300">
                  Brief time
                  <input
                    type="time"
                    value={settings.brief_time}
                    onChange={(event) =>
                      setSettings((current) => ({ ...current, brief_time: event.target.value }))
                    }
                    className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                  />
                </label>
                <label className="text-sm text-slate-300">
                  Timezone
                  <input
                    value={settings.timezone}
                    onChange={(event) =>
                      setSettings((current) => ({ ...current, timezone: event.target.value }))
                    }
                    className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                  />
                </label>
                <label className="text-sm text-slate-300">
                  Monitor every (hours)
                  <input
                    type="number"
                    min="1"
                    max="168"
                    value={settings.monitor_freq_hours}
                    onChange={(event) =>
                      setSettings((current) => ({
                        ...current,
                        monitor_freq_hours: event.target.value,
                      }))
                    }
                    className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                  />
                </label>
                <label className="text-sm text-slate-300">
                  Source refresh (days)
                  <input
                    type="number"
                    min="1"
                    max="90"
                    value={settings.refresh_freq_days}
                    onChange={(event) =>
                      setSettings((current) => ({
                        ...current,
                        refresh_freq_days: event.target.value,
                      }))
                    }
                    className="mt-2 block w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2"
                  />
                </label>
                <label className="flex items-center gap-2 text-sm text-slate-300">
                  <input
                    type="checkbox"
                    checked={settings.audit_enabled}
                    onChange={(event) =>
                      setSettings((current) => ({
                        ...current,
                        audit_enabled: event.target.checked,
                      }))
                    }
                    className="accent-cyan-600"
                  />
                  Monthly audit enabled
                </label>
                <button
                  type="submit"
                  disabled={settingsSaving}
                  className="w-fit rounded-lg bg-cyan-700 px-4 py-2.5 text-sm font-medium md:col-span-2"
                >
                  {settingsSaving ? 'Saving…' : 'Save settings'}
                </button>
              </form>
            ) : (
              <p className="text-sm text-slate-400">Loading settings…</p>
            )}

            <div className="grid gap-4 lg:grid-cols-2">
              <section className="space-y-3 rounded-xl border border-slate-800 bg-slate-900 p-5">
                <h3 className="font-medium">Manual jobs</h3>
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={handleWeeklyJob} className="rounded border border-cyan-800 px-3 py-2 text-xs text-cyan-300">
                    Run weekly
                  </button>
                  <button type="button" onClick={handleRunAudit} className="rounded border border-violet-800 px-3 py-2 text-xs text-violet-300">
                    Run audit
                  </button>
                  <button type="button" onClick={handleMonthlyJob} className="rounded border border-violet-700 px-3 py-2 text-xs text-violet-300">
                    Run monthly job
                  </button>
                  <button type="button" onClick={handleReassess} className="rounded border border-amber-800 px-3 py-2 text-xs text-amber-300">
                    Reassess context
                  </button>
                  <button type="button" onClick={handleScheduleTest} className="rounded border border-emerald-800 px-3 py-2 text-xs text-emerald-300">
                    Schedule 2-minute test
                  </button>
                </div>
                {reassessment && (
                  <div className="border-t border-slate-800 pt-3 text-sm text-slate-400">
                    <p>{reassessment.what_changed_and_why}</p>
                    <p className="mt-2 text-xs">Added sources: {reassessment.added_sources.length}; added competitors: {reassessment.added_competitors.length}</p>
                  </div>
                )}
              </section>
              <section className="space-y-3 rounded-xl border border-slate-800 bg-slate-900 p-5">
                <h3 className="font-medium">Failed runs</h3>
                {failures.length === 0 ? (
                  <p className="text-sm text-slate-400">No recorded failures.</p>
                ) : (
                  failures.slice(0, 10).map((failure) => (
                    <article key={failure.id} className="border-t border-slate-800 pt-3 text-xs">
                      <p className="font-medium text-red-300">{failure.job}</p>
                      <p className="mt-1 break-words text-slate-400">{failure.error}</p>
                    </article>
                  ))
                )}
              </section>
            </div>

            <section className="space-y-3 rounded-xl border border-slate-800 bg-slate-900 p-5">
              <h3 className="font-medium">Audit reports</h3>
              {auditReports.length === 0 ? (
                <p className="text-sm text-slate-400">No audit reports yet.</p>
              ) : (
                auditReports.slice(0, 5).map((report) => (
                  <article key={report.id} className="border-t border-slate-800 pt-3">
                    <p className="text-sm text-slate-300">{new Date(report.created_at).toLocaleString()}</p>
                    <pre className="mt-2 whitespace-pre-wrap text-xs leading-5 text-slate-400">{report.markdown}</pre>
                  </article>
                ))
              )}
            </section>
          </section>
        )}

        {![
          'Overview',
          'Company setup',
          'Profile',
          'Interview',
          'Signal Stack',
          'Sources',
          'Intelligence feed',
        ].includes(activePage) && (
          <section className="mt-8 rounded-2xl border border-slate-800 bg-slate-900 p-6">
            <h2 className="text-xl font-medium">{activePage} is not implemented yet</h2>
          </section>
        )}
      </main>
    </div>
  )
}

export default App
