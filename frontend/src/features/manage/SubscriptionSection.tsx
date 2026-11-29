// Subscription accounts: off until the risk is acknowledged here. The checkbox saves the
// acknowledgement and installs CLIProxyAPI; sign-in, the model and the provider follow.
import { useQueryClient } from '@tanstack/react-query';
import { CheckCircle2 } from 'lucide-react';
import { useId, useState } from 'react';
import { api, call, errorText } from '../../api/client';
import { Button, Spinner } from '../../components/ui';
import { useT } from '../../lib/i18n';
import { keys, useSettings, useSubscription } from '../../lib/queries';

const REPO = 'https://github.com/router-for-me/CLIProxyAPI';
const KINDS = ['claude', 'chatgpt', 'gemini'] as const;
const DEFAULT_MODEL = 'claude-haiku-5-5';

export function SubscriptionSection() {
  const t = useT();
  const client = useQueryClient();
  const { data } = useSubscription();
  const { data: settings } = useSettings();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [chosen, setChosen] = useState('');
  const [loginUrl, setLoginUrl] = useState<string | null>(null);
  const riskId = useId();
  if (!data) return null;
  const inUse = settings?.fields.find((f) => f.env === 'GRAPHME_PROVIDER')?.value === 'subscription';
  // The program runs -- and lists its models -- only once it is chosen: until then the default.
  const offered = data.models.length ? data.models : [DEFAULT_MODEL];
  const current = settings?.fields.find((f) => f.env === 'GRAPHME_MODEL')?.value ?? '';
  const model = chosen || [current, DEFAULT_MODEL].find((m) => offered.includes(m)) || offered[0];
  const act = async (work: () => Promise<unknown>) => {
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(errorText(e));
    } finally {
      await client.invalidateQueries({ queryKey: keys.subscription });
      await client.invalidateQueries({ queryKey: keys.settings });
      setBusy(false);
    }
  };
  const put = (values: Record<string, string>) => call(api.PUT('/v1/settings', { body: { values } }));
  const accept = (on: boolean) => act(async () => {
    await put({ GRAPHME_SUBSCRIPTION_ACCEPTED: String(on) });
    if (on && !data.installed) await call(api.POST('/v1/subscription/install'));
  });
  return (
    <details className="rounded-lg border border-line p-3" data-testid="subscription-section">
      <summary className="cursor-pointer text-sm font-medium text-muted hover:text-fg">{t('subTitle')}</summary>
      <div className="mt-4 grid gap-3">
        <p id={riskId} className="text-xs leading-5 text-muted">{t('subRisk')}</p>
        <p className="flex gap-3 text-xs">
          <a className="text-accent underline" href={REPO} target="_blank" rel="noreferrer">CLIProxyAPI</a>
          <a className="text-accent underline" href={`${REPO}/blob/main/LICENSE`} target="_blank" rel="noreferrer">{t('subLicense')}</a>
        </p>
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" className="accent-[var(--accent)]" checked={data.accepted} disabled={busy || inUse}
            aria-describedby={riskId} onChange={(e) => void accept(e.target.checked)} />
          {t('subAccept')}
        </label>
        {inUse && <p className="text-xs text-faint">{t('subAcceptLocked')}</p>}
        {data.accepted && data.error && !data.fetching && <p role="alert" className="text-xs text-danger-fg">{data.error}</p>}
        {data.accepted && !data.installed && !data.fetching && (
          <div><Button type="button" size="sm" variant="secondary" disabled={busy}
            onClick={() => void act(() => call(api.POST('/v1/subscription/install')))}>{t('subInstallAgain')}</Button></div>
        )}
        {data.accepted && data.fetching && (
          <span className="flex items-center gap-1.5 text-xs text-muted">
            <Spinner className="size-3" />
            {t('subInstalling', data.fetching.total ? Math.floor((100 * data.fetching.done) / data.fetching.total) : 0)}
          </span>
        )}
        {data.accepted && data.installed && (
          <>
            <div className="flex flex-wrap gap-2">
              {KINDS.map((kind) => (
                <Button key={kind} type="button" size="sm" variant="secondary" disabled={busy || !!data.signing_in}
                  onClick={() => void act(async () => {
                    const r = await call(api.POST('/v1/subscription/sign-in/{kind}', { params: { path: { kind } } }));
                    setLoginUrl(r.url);
                  })}>
                  {t('subSignIn', kind)}
                </Button>
              ))}
            </div>
            {data.signing_in && (
              <p role="status" className="flex items-center gap-2 text-xs text-muted">
                <Spinner className="size-3" />{t('subSigningIn')}
                {loginUrl?.startsWith('https:') && <a className="text-accent underline" href={loginUrl} target="_blank" rel="noreferrer">{t('subOpenLogin')}</a>}
              </p>
            )}
            {data.accounts.length > 0 && (
              <ul className="grid gap-1" aria-label={t('subAccounts')}>
                {data.accounts.map((a) => (
                  <li key={a.name} className="flex items-center gap-2 text-sm">
                    <CheckCircle2 className="size-3.5 text-ok" />{a.name}
                    <Button type="button" size="sm" variant="ghost" disabled={busy} aria-label={`${t('subSignOut')} ${a.name}`}
                      onClick={() => void act(() => call(api.DELETE('/v1/subscription/accounts/{name}', {
                        params: { path: { name: a.name } } })))}>
                      {t('subSignOut')}
                    </Button>
                  </li>
                ))}
              </ul>
            )}
            {data.accounts.length > 0 && (
              <label className="grid gap-1 text-sm font-medium">
                {t('subModel')}
                <select className="h-8 w-full rounded-md border border-line bg-panel px-2 text-sm font-normal text-fg focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20"
                  value={model} onChange={(e) => setChosen(e.target.value)}>
                  {offered.map((m) => <option key={m} value={m}>{m}</option>)}
                </select>
              </label>
            )}
            <div className="flex items-center gap-2">
              {data.accounts.length > 0 && (inUse ? <span className="text-xs text-ok">{t('subInUse')}</span> : (
                <Button type="button" size="sm" variant="primary" disabled={busy}
                  onClick={() => void act(() => put({ GRAPHME_PROVIDER: 'subscription', GRAPHME_MODEL: model }))}>
                  {t('subUse')}
                </Button>
              ))}
              <Button type="button" size="sm" variant="ghost" disabled={busy || inUse || !!data.fetching}
                onClick={() => void act(() => call(api.DELETE('/v1/subscription')))}>
                {t('subRemove')}
              </Button>
            </div>
          </>
        )}
        {error && <p role="alert" className="text-xs text-danger-fg">{error}</p>}
      </div>
    </details>
  );
}
