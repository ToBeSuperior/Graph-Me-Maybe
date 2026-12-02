// The period a question is kept to, as the composer offers it: every date (the default; a period
// the question names still weighs in its search), the last days, or two days chosen.
export type PeriodChoice =
  | { kind: 'all' }
  | { kind: 'last'; days: number }
  | { kind: 'range'; since: string; until: string };

/** What a turn sends for it (`TurnRequest.since`, `until`, `read_period`). */
export interface PeriodAsked { since?: string; until?: string; read_period?: boolean }

export const LAST_DAYS = [7, 30, 90, 365] as const;

const day = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

export function periodAsked(choice: PeriodChoice, today = new Date()): PeriodAsked {
  if (choice.kind === 'all') return {};
  if (choice.kind === 'last') {
    const since = new Date(today);
    since.setDate(since.getDate() - choice.days);
    return { since: day(since), until: day(today) };
  }
  return { ...(choice.since ? { since: choice.since } : {}), ...(choice.until ? { until: choice.until } : {}) };
}

/** The period as the home question's address carries it (`&since=&until=&all=1`), so the
 * conversation it begins asks its first turn with it. */
export function periodToAddress(asked: PeriodAsked): string {
  return [asked.since && `since=${asked.since}`, asked.until && `until=${asked.until}`,
    asked.read_period === false && 'all=1'].filter(Boolean).map((p) => `&${p}`).join('');
}

export function periodFromAddress(params: URLSearchParams): PeriodAsked {
  const day = (v: string | null) => (v && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : undefined);
  const since = day(params.get('since'));
  const until = day(params.get('until'));
  return { ...(since ? { since } : {}), ...(until ? { until } : {}), ...(params.get('all') === '1' ? { read_period: false } : {}) };
}
