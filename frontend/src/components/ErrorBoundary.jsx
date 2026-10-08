import { Component } from 'react'
import ErrorNotice from './ErrorNotice'
import { reloadPage } from '../reload'

export const CRASH_MESSAGE = 'Something went wrong while showing this page. Please reload and try again.'

// Without this, a render error unmounts the whole app and leaves a blank page.
// The real error goes to the console for debugging, never to the screen.
export default class ErrorBoundary extends Component {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error) {
    console.error(error)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <div className="notice-wrap">
        <ErrorNotice title="This page hit a snag" message={CRASH_MESSAGE} onRetry={reloadPage} retryLabel="Reload" />
      </div>
    )
  }
}
