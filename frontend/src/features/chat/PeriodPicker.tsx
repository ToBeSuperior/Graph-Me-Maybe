// The period a question is kept to, chosen beside a question box: read from the question (the
// default), every date, the last days, or two days typed in.
import { useT } from '../../lib/i18n';
import { LAST_DAYS, type PeriodChoice } from './period';

export function PeriodSelect({ value, onChange }: { value: PeriodChoice; onChange: (next: PeriodChoice) => void }) {
  const t = useT();
  return (
    <select value={value.kind === 'last' ? `last${value.days}` : value.kind} aria-label={t('period')} title={t('periodTip')}
      onChange={(e) => {
        const v = e.target.value;
        onChange(v === 'question' || v === 'all' ? { kind: v } : v === 'range' ? { kind: 'range', since: '', until: '' }
          : { kind: 'last', days: Number(v.slice(4)) });
      }}
      className="shrink-0 rounded border border-line bg-subtle px-1 py-0.5 text-xs text-muted outline-none">
      <option value="question">{t('periodQuestion')}</option>
      <option value="all">{t('periodAll')}</option>
      {LAST_DAYS.map((n) => <option key={n} value={`last${n}`}>{t('periodLast', n)}</option>)}
      <option value="range">{t('periodRange')}</option>
    </select>
  );
}

/** The two days of a chosen range, shown only while one is chosen. */
export function PeriodDates({ value, onChange }: { value: PeriodChoice; onChange: (next: PeriodChoice) => void }) {
  const t = useT();
  if (value.kind !== 'range') return null;
  return (
    <div className="flex flex-wrap items-center gap-1.5 pt-1.5 text-xs text-muted">
      <input type="date" value={value.since} aria-label={t('periodSince')} max={value.until || undefined}
        onChange={(e) => onChange({ ...value, since: e.target.value })} className="rounded border border-line bg-subtle px-1 py-0.5" />
      ~
      <input type="date" value={value.until} aria-label={t('periodUntil')} min={value.since || undefined}
        onChange={(e) => onChange({ ...value, until: e.target.value })} className="rounded border border-line bg-subtle px-1 py-0.5" />
    </div>
  );
}
