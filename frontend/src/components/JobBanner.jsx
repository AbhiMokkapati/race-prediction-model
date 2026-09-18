export default function JobBanner({ job }) {
  if (!job) return null

  if (job.status === 'failed') {
    return (
      <div className="banner error">
        <span>Failed: {job.error_text || 'unknown error'}</span>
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
