import { describe, expect, it } from 'vitest';
import { periodAsked, periodFromAddress, periodToAddress } from './period';

const today = new Date(2026, 11, 1); // 1 December 2026, local

describe('periodAsked', () => {
  it('leaves the question to name its period by default', () => {
    expect(periodAsked({ kind: 'question' }, today)).toEqual({});
  });
  it('asks every date without reading the question', () => {
    expect(periodAsked({ kind: 'all' }, today)).toEqual({ read_period: false });
  });
  it('counts the last days back from today', () => {
    expect(periodAsked({ kind: 'last', days: 30 }, today)).toEqual({ since: '2026-11-01', until: '2026-12-01' });
  });
  it('sends the days chosen, either end open', () => {
    expect(periodAsked({ kind: 'range', since: '2026-09-01', until: '' }, today)).toEqual({ since: '2026-09-01', read_period: false });
  });
});

describe('period in the address', () => {
  it('goes into the home question\'s address and comes back the same', () => {
    for (const asked of [{}, { read_period: false }, { since: '2026-11-01', until: '2026-11-30' },
      { since: '2026-09-01', read_period: false }]) {
      expect(periodFromAddress(new URLSearchParams(periodToAddress(asked)))).toEqual(asked);
    }
  });
});
