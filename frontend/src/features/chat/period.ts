// The period a question is kept to, as the composer offers it: read from the question itself
// (the server reads "지난달", "최근 3개월"), every date, the last days, or two days chosen.
export type PeriodChoice =
  | { kind: 'question' }
  | { kind: 'all' }
  | { kind: 'last'; days: number }
  | { kind: 'range'; since: string; until: string };

/** What a turn sends for it (`TurnRequest.since`, `until`, `read_period`). */
export interface PeriodAsked { since?: string; until?: string; read_period?: boolean }

export const LAST_DAYS = [7, 30, 90, 365] as const;

const day = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

export function periodAsked(choice: PeriodChoice, today = new Date()): PeriodAsked {
  if (choice.kind === 'question') return {};
  if (choice.kind === 'all') return { read_period: false };
  if (choice.kind === 'last') {
    const since = new Date(today);
    since.setDate(since.getDate() - choice.days);
    return { since: day(since), until: day(today) };
  }
  return { ...(choice.since ? { since: choice.since } : {}), ...(choice.until ? { until: choice.until } : {}), read_period: false };
}
