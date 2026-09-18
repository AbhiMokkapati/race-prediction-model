import { describe, expect, it } from 'vitest'
import { accuracyTone } from '../PredictionPanel'

describe('accuracyTone', () => {
  it('is "hit" only for an exact match', () => {
    expect(accuracyTone(3, 3)).toBe('hit')
    expect(accuracyTone(3, '3')).toBe('hit')
  })

  it('is "near" within two places either way', () => {
    expect(accuracyTone(3, 5)).toBe('near')
    expect(accuracyTone(5, 3)).toBe('near')
    expect(accuracyTone(1, 2)).toBe('near')
  })

  it('is "miss" further off than two places', () => {
    expect(accuracyTone(1, 4)).toBe('miss')
    expect(accuracyTone(10, 1)).toBe('miss')
  })

  it('is "none" when there is no actual result', () => {
    expect(accuracyTone(3, null)).toBe('none')
    expect(accuracyTone(3, undefined)).toBe('none')
  })
})
