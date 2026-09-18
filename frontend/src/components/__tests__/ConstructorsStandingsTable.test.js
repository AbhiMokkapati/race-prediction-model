// Regression tests for the sort-key/data-field mismatch found in the
// 2026-09 correctness audit: COLUMNS declared `key: 'drivers'` for the
// "Drivers" column, but groupByConstructor's actual field is `driverCodes`.
// Clicking that header did nothing - both values were `undefined`, and the
// comparator's numeric fallback (`av - bv`) produced NaN for every pair,
// which leaves Array.prototype.sort's order effectively unchanged. No
// error, no console warning - a render-only test could easily miss this,
// which is why sortTeams/groupByConstructor/COLUMNS are tested directly
// here instead of only through the rendered component.
import { describe, expect, it } from 'vitest'
import { COLUMNS, groupByConstructor, sortTeams } from '../ConstructorsStandingsTable'

const DRIVER_ROWS = [
  { driver: 'VER', team: 'Red Bull', races: 10, wins: 5, podiums: 8, poles: 4, points: 250 },
  { driver: 'PER', team: 'Red Bull', races: 10, wins: 1, podiums: 3, poles: 0, points: 120 },
  { driver: 'HAM', team: 'Mercedes', races: 10, wins: 2, podiums: 6, poles: 2, points: 180 },
]

describe('every COLUMNS key exists on a grouped team object', () => {
  const [team] = groupByConstructor(DRIVER_ROWS)

  for (const col of COLUMNS) {
    it(`"${col.key}" (${col.label} column) is a real field on the grouped data`, () => {
      expect(team).toHaveProperty(col.key)
    })
  }
})

describe('sortTeams', () => {
  it('sorts by the Drivers column without producing NaN order', () => {
    const teams = groupByConstructor(DRIVER_ROWS)
    const sorted = sortTeams(teams, 'driverCodes', 'asc')

    // Every team must still be present (a NaN-comparator sort can silently
    // corrupt element positions on some engines, not just "not reorder").
    expect(sorted).toHaveLength(2)
    expect(sorted.map(t => t.team).sort()).toEqual(['Mercedes', 'Red Bull'])

    const codes = sorted.map(t => t.driverCodes.join(' / '))
    const expected = [...codes].sort((a, b) => a.localeCompare(b))
    expect(codes).toEqual(expected)
  })

  it('sorts numerically by points, descending', () => {
    const teams = groupByConstructor(DRIVER_ROWS)
    const sorted = sortTeams(teams, 'points', 'desc')
    // Red Bull: 250 + 120 = 370, Mercedes: 180
    expect(sorted[0].team).toBe('Red Bull')
    expect(sorted[0].points).toBe(370)
    expect(sorted[1].team).toBe('Mercedes')
  })
})

describe('groupByConstructor', () => {
  it('sums per-driver stats into per-team totals', () => {
    const [redBull] = groupByConstructor(DRIVER_ROWS).filter(t => t.team === 'Red Bull')
    expect(redBull.wins).toBe(6)
    expect(redBull.podiums).toBe(11)
    expect(redBull.driverCodes).toEqual(['VER', 'PER'])
  })
})
