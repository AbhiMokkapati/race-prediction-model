// One look for every user-facing problem message: an icon badge, a short
// title, a plain-language explanation and (when retrying can help) a button.
// Callers pass friendly text only - never raw errors, status codes or server
// strings (see describeError in api.js).

function Icon({ variant }) {
  if (variant === 'info') {
    return (
      <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
           strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
        <circle cx="12" cy="12" r="9" />
        <path d="M12 7v5l3 2" />
      </svg>
    )
  }
  return (
    <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor"
         strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 3.5 2.8 19.5h18.4L12 3.5Z" />
      <path d="M12 10v4.5M12 17.4v.1" />
    </svg>
  )
}

export default function ErrorNotice({ variant = 'error', title, message, onRetry, retryLabel = 'Try again' }) {
  return (
    <div className={`notice notice-${variant}`} role={variant === 'error' ? 'alert' : 'status'}>
      <span className="notice-icon"><Icon variant={variant} /></span>
      <div className="notice-body">
        <p className="notice-title">{title}</p>
        <p className="notice-message">{message}</p>
      </div>
      {onRetry && (
        <button type="button" className="notice-action" onClick={onRetry}>{retryLabel}</button>
      )}
    </div>
  )
}
