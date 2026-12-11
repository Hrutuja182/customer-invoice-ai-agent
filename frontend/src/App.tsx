import { useEffect, useRef, useState } from 'react'
import type { ChangeEvent, DragEvent } from 'react'
import './App.css'

type InvoiceData = {
  invoice_number: string | null
  invoice_date: string | null
  due_date: string | null
  customer: string | null
  customer_address: string | null
  customer_vat_id: string | null
  order_id: string | null
  payment_terms_days: string | null
  net_amount: string | null
  tax_amount: string | null
  total_amount: string | null
  currency: string | null
}

type Issue = {
  type: string
  field: string
  message: string
}

type Check = {
  name: string
  description: string
  passed: boolean
}

type UploadResult = {
  filename: string
  size_bytes: number
  page_count: number
  preview_image: string
  extracted_data: InvoiceData
  validation: {
    recommendation: string
    issues: Issue[]
    issue_count: number
    checks: Check[]
  }
}

type FieldKey = Exclude<keyof InvoiceData, 'currency'>

const FIELDS: { key: FieldKey; label: string; amount?: boolean }[] = [
  { key: 'invoice_number', label: 'Invoice number' },
  { key: 'invoice_date', label: 'Invoice date' },
  { key: 'due_date', label: 'Due date' },
  { key: 'customer', label: 'Customer' },
  { key: 'customer_address', label: 'Address' },
  { key: 'customer_vat_id', label: 'VAT ID' },
  { key: 'order_id', label: 'Order ID' },
  { key: 'payment_terms_days', label: 'Payment terms (days)' },
  { key: 'net_amount', label: 'Net amount', amount: true },
  { key: 'tax_amount', label: 'Tax amount', amount: true },
  { key: 'total_amount', label: 'Total amount', amount: true },
]

const STEPS = ['Upload', 'Extract', 'Validate', 'Review']

type Decision = 'approved' | 'correction' | 'rejected' | null

const DECISION_TEXT: Record<Exclude<Decision, null>, string> = {
  approved: 'Approved: ready to send',
  correction: 'Sent back for correction',
  rejected: 'Rejected',
}

export default function App() {
  const [apiStatus, setApiStatus] = useState('checking...')
  const [file, setFile] = useState<File | null>(null)
  const [result, setResult] = useState<UploadResult | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(false)
  const [decision, setDecision] = useState<Decision>(null)
  const [dragOver, setDragOver] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  useEffect(() => {
    fetch('/api/health')
      .then(r => r.json())
      .then(d => setApiStatus(d.status))
      .catch(() => setApiStatus('backend not reachable'))
  }, [])

  async function processFile(selected: File) {
    setError(null)
    setResult(null)
    setDecision(null)
    setFile(selected)
    setLoading(true)

    try {
      const form = new FormData()
      form.append('file', selected)

      const res = await fetch('/api/upload', { method: 'POST', body: form })
      const data = await res.json()

      if (!res.ok) {
        throw new Error(data.detail ?? 'Upload failed')
      }
      setResult(data)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Something went wrong')
    } finally {
      setLoading(false)
    }
  }

  function handleSelect(e: ChangeEvent<HTMLInputElement>) {
    const selected = e.target.files?.[0]
    if (selected) processFile(selected)
    e.target.value = '' // allows choosing the same file again
  }

  function handleDrop(e: DragEvent<HTMLDivElement>) {
    e.preventDefault()
    setDragOver(false)
    const dropped = e.dataTransfer.files?.[0]
    if (dropped) processFile(dropped)
  }

  function reset() {
    setFile(null)
    setResult(null)
    setError(null)
    setDecision(null)
  }

  // which step is active
  let activeStep = 0
  if (loading) activeStep = 1
  else if (result && !decision) activeStep = 3
  else if (result && decision) activeStep = 4

  const issuesByField: Record<string, Issue[]> = {}
  result?.validation.issues.forEach(issue => {
    issuesByField[issue.field] = [...(issuesByField[issue.field] ?? []), issue]
  })

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <div className="logo">IC</div>
          <div>
            <h1> Customer Invoice Processing</h1>
            <p>Check customer invoices before they are sent</p>
          </div>
        </div>
        <div className="status-pill">
          <span className={`dot ${apiStatus === 'ok' ? 'on' : ''}`} />
          Backend: {apiStatus}
        </div>
      </header>

      <nav className="steps" aria-label="Processing steps">
        {STEPS.map((step, index) => {
          const state = index < activeStep ? 'done' : index === activeStep ? 'active' : ''
          return (
            <div key={step} style={{ display: 'contents' }}>
              <div className={`step ${state}`}>
                <span className="circle">{state === 'done' ? '✓' : index + 1}</span>
                {step}
              </div>
              {index < STEPS.length - 1 && <div className="step-line" />}
            </div>
          )
        })}
      </nav>

      {error && <div className="error">{error}</div>}

      <div className="grid">
        {/* left: the PDF */}
        <section className="card preview">
          {result ? (
            <img
              className="page-image"
              alt="First page of the uploaded invoice"
              src={`data:image/png;base64,${result.preview_image}`}
            />
          ) : file ? (
            <div className="placeholder">
              {error ? 'The invoice could not be processed.' : 'Reading the document...'}
            </div>
          ) : (
            <div
              className={`dropzone ${dragOver ? 'over' : ''}`}
              onClick={() => inputRef.current?.click()}
              onDragOver={e => {
                e.preventDefault()
                setDragOver(true)
              }}
              onDragLeave={() => setDragOver(false)}
              onDrop={handleDrop}
            >
              <strong>Upload a customer invoice</strong>
              <span>Drag a PDF here or click to choose a file</span>
              <button className="btn" type="button">Choose PDF</button>
            </div>
          )}
          <input
            ref={inputRef}
            className="hidden-input"
            type="file"
            accept="application/pdf"
            onChange={handleSelect}
          />
        </section>

        {/* middle: extracted data */}
        <section className="card">
          <h2>Extracted Data</h2>
          {loading && <p className="empty">Extracting and checking invoice...</p>}
          {!loading && !result && (
            <p className="empty">The fields found on the invoice will appear here.</p>
          )}
          {result &&
            FIELDS.map(field => {
              const value = result.extracted_data[field.key]
              const flagged = issuesByField[field.key]
              const missing = !value
              const shown =
                value && field.amount && result.extracted_data.currency
                  ? `${value} ${result.extracted_data.currency}`
                  : value
              return (
                <div key={field.key} className={`row ${flagged ? 'flagged' : ''}`}>
                  <span className="label">{field.label}</span>
                  <span className={`value ${missing ? 'missing' : ''}`}>
                    {missing ? 'Not detected' : shown}
                    {flagged?.map((issue, i) => (
                      <span key={i} className="flag-message">{issue.message}</span>
                    ))}
                  </span>
                  <span className={`icon ${flagged || missing ? 'bad' : 'ok'}`}>
                    {flagged || missing ? '!' : '✓'}
                  </span>
                </div>
              )
            })}
        </section>

        {/* right: document, checks, review */}
        <section className="card">
          <h2>Document</h2>
          {file ? (
            <div className="file-box">
              <div className="file-icon">PDF</div>
              <div>
                <div className="file-name">{file.name}</div>
                <div className="file-meta">
                  {(file.size / 1024).toFixed(0)} KB
                  {result ? ` · ${result.page_count} page(s)` : ''}
                </div>
              </div>
            </div>
          ) : (
            <p className="empty">No document yet.</p>
          )}

          {result && (
            <>
              <h3>Recommendation</h3>
              <span className={`badge ${result.validation.recommendation}`}>
                {result.validation.recommendation.replaceAll('_', ' ')}
              </span>
              <p className="note">Method: rule-based checks (no AI)</p>
              <h3>Checks</h3>
              {result.validation.checks.map(check => (
                <div key={check.name} className="check">
                  <span className={`icon ${check.passed ? 'ok' : 'bad'}`}>
                    {check.passed ? '✓' : '✕'}
                  </span>
                  {check.description}
                </div>
              ))}

              {result.validation.issues.length > 0 && (
                <>
                  <h3>Issues ({result.validation.issue_count})</h3>
                  {result.validation.issues.map((issue, index) => (
                    <div key={index} className="issue">
                      <strong>{issue.type.replaceAll('_', ' ')}</strong>
                      {issue.message}
                    </div>
                  ))}
                </>
              )}

              <h3>Human review</h3>
              {decision ? (
                <div className="decision">{DECISION_TEXT[decision]}</div>
              ) : (
                <div className="actions">
                  <button className="btn ok" onClick={() => setDecision('approved')}>
                    Approve
                  </button>
                  <button className="btn secondary" onClick={() => setDecision('correction')}>
                    Send back
                  </button>
                  <button className="btn bad" onClick={() => setDecision('rejected')}>
                    Reject
                  </button>
                </div>
              )}
              <p className="note">
                The decision is always made by a person. It is not saved yet.
              </p>
            </>
          )}

          {file && (
            <>
              <h3>New invoice</h3>
              <button className="btn secondary" onClick={reset}>Upload another</button>
            </>
          )}
        </section>
      </div>
    </div>
  )
}