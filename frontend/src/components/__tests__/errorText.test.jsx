// Users must never see raw error text. JobBanner used to print the backend's
// error_text verbatim (exception strings, URLs, status codes).
import { describe, expect, it } from 'vitest'
import { renderToStaticMarkup } from 'react-dom/server'
import JobBanner, { JOB_FAILED_MESSAGE } from '../JobBanner'
import ErrorBoundary, { CRASH_MESSAGE } from '../ErrorBoundary'

// renderToStaticMarkup HTML-escapes apostrophes
const escaped = (text) => text.replace(/'/g, '&#x27;')

describe('JobBanner', () => {
  it('ignores the backend error_text on a failed job', () => {
    const html = renderToStaticMarkup(
      <JobBanner job={{ status: 'failed', error_text: 'HTTPError 429 at https://api.internal/x?key=abc' }} />,
    )
    expect(html).toContain(escaped(JOB_FAILED_MESSAGE))
    expect(html).not.toMatch(/429|HTTPError|internal|key=|unknown error/i)
  })

  it('shows a title and a retry button, not a bare red strip', () => {
    const html = renderToStaticMarkup(<JobBanner job={{ status: 'failed' }} />)
    expect(html).toContain('role="alert"')
    expect(html).toContain('Try again')
  })

  it('shows the same sentence when there is no error_text', () => {
    const html = renderToStaticMarkup(<JobBanner job={{ status: 'failed' }} />)
    expect(html).toContain(escaped(JOB_FAILED_MESSAGE))
  })
})

describe('ErrorBoundary', () => {
  it('turns a render crash into a friendly message', () => {
    expect(ErrorBoundary.getDerivedStateFromError(new Error('TypeError: x is undefined'))).toEqual({ failed: true })

    const boundary = new ErrorBoundary({ children: 'child' })
    boundary.state = { failed: true }
    const html = renderToStaticMarkup(boundary.render())
    expect(html).toContain(CRASH_MESSAGE)
    expect(html).not.toMatch(/TypeError|undefined/)
  })
})
