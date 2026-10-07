// A raw AxiosError string ("AxiosError: Request failed with status code 403")
// used to be shown straight to users. friendlyError must never leak status
// codes or library names, whatever the failure looks like.
import { describe, expect, it } from 'vitest'
import { friendlyError } from '../api'

const cases = {
  403: { response: { status: 403 }, message: 'Request failed with status code 403', name: 'AxiosError' },
  404: { response: { status: 404 }, message: 'Request failed with status code 404' },
  500: { response: { status: 500 }, message: 'Request failed with status code 500' },
  network: { code: 'ERR_NETWORK', message: 'Network Error' },
  unknown: new Error('boom'),
}

describe('friendlyError', () => {
  for (const [name, err] of Object.entries(cases)) {
    it(`never exposes raw details for ${name}`, () => {
      const msg = friendlyError(err)
      expect(msg).not.toMatch(/axios|status code|\b\d{3}\b|Network Error|boom/i)
      expect(msg.length).toBeGreaterThan(10)
    })
  }
})
