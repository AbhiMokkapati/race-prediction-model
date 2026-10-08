// The backend's error_text is for logs, not users - it can hold exception
// strings, URLs or status codes. Failed jobs always show this fixed sentence.
export const JOB_FAILED_MESSAGE = "We couldn't load this data right now. Please try again in a few minutes."

export default function JobBanner({ job }) {
  if (!job) return null

  if (job.status === 'failed') {
    return (
      <div className="banner error">
        <span>{JOB_FAILED_MESSAGE}</span>
      </div>
    )
  }

  return (
    <div className="banner">
      <span className="spinner" />
      <span>{job.progress_text || 'Working...'}</span>
    </div>
  )
}
