// Mail as a source: an account Thunderbird keeps is connected (`ThunderbirdConnect`) and counted;
// a small mailbox is read at once, a large one asked about -- read all, or only the last months --
// before one message is read (`read_if_small` on the server).
// Each account is read into a workspace of its own. Thunderbird is the one way a mailbox is
// connected here: it signs in to Gmail, Outlook or any other service itself.
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, call, errorText } from '../../api/client';
import type { components } from '../../api/schema';
import { Button, Input, Spinner } from '../../components/ui';
import { useLang, useT } from '../../lib/i18n';
import { keys } from '../../lib/queries';
import { PageHeader } from './ManageLayout';
import { Link } from 'react-router-dom';

type Account = components['schemas']['MailAccount'];


const size = (bytes: number) => bytes >= 1e9 ? `${Math.round(bytes / 1e8) / 10} GB`
  : bytes >= 1e6 ? `${Math.round(bytes / 1e6)} MB` : `${Math.round(bytes / 1e3)} KB`;

/** The date `months` months before today, as the server takes it (a day, UTC). */
function monthsAgo(months: number, now = new Date()) {
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - months, now.getUTCDate()));
  return d.toISOString().slice(0, 10);
}

export function MailPage() {
  const t = useT();
  const accounts = useQuery({ queryKey: keys.mail, queryFn: () => call(api.GET('/v1/mail/accounts')),
    // Followed while an account is counted or read.
    refetchInterval: (q) => (q.state.data?.some((a) => a.state === 'reading' || a.state === 'counting' || a.state === 'waiting') ? 2000 : false) });
  return (
    <div>
      <PageHeader title={t('mailTitle')} description={t('mailBody')} />
      <div className="grid max-w-2xl gap-4 p-6 text-sm">
        {!accounts.data ? <Spinner /> : accounts.data.map((a) => <AccountCard key={a.id} account={a} />)}
        {accounts.data?.length === 0 && <p className="text-muted">{t('mailNone')}</p>}
        {!!accounts.data?.length && <StartAtLogin />}
        <ThunderbirdConnect connected={!!accounts.data?.some((a) => a.kind === 'thunderbird')} />
      </div>
    </div>
  );
}

/** Asked once mail is connected: new mail keeps coming only while Graph-Me-Maybe runs (and starts
 * Thunderbird), so starting it at login is offered -- once; "not now" is remembered here. */
function StartAtLogin() {
  const t = useT();
  const client = useQueryClient();
  const [dismissed, setDismissed] = useState(() => { try { return localStorage.getItem('loginAsked') === '1'; } catch { return false; } });
  const item = useQuery({ queryKey: ['login-item'], queryFn: () => call(api.GET('/v1/login-item')) });
  const change = useMutation({
    mutationFn: (enabled: boolean) => call(api.PUT('/v1/login-item', { body: { enabled } })),
    onSuccess: (said) => client.setQueryData(['login-item'], said),
  });
  const later = () => { try { localStorage.setItem('loginAsked', '1'); } catch { /* storage off */ } setDismissed(true); };
  if (!item.data?.supported || item.data.enabled || dismissed) return null;
  return (
    <section className="grid gap-2 rounded-xl border border-accent/40 bg-accent-soft p-4" aria-label={t('loginAsk')}>
      <p>{t('loginAsk')}</p>
      <div className="flex flex-wrap gap-2">
        <Button variant="primary" size="sm" busy={change.isPending} onClick={() => change.mutate(true)}>{t('loginYes')}</Button>
        <Button variant="ghost" size="sm" onClick={later}>{t('loginLater')}</Button>
      </div>
      {change.error && <p role="alert" className="text-danger-fg">{errorText(change.error)}</p>}
    </section>
  );
}

/** Thunderbird on this computer: installed from Mozilla when it is not here (asked first), opened
 * so its own first run adds a mail account and signs in to it, and the accounts it keeps listed to
 * connect -- with no sign-in here. While Thunderbird is open for a new account, the list is looked
 * at again every few seconds, so the account shows as soon as Thunderbird has it. */
function ThunderbirdConnect({ connected }: { connected: boolean }) {
  const t = useT();
  const { lang } = useLang();
  const client = useQueryClient();
  const [opened, setOpened] = useState(false);
  const app = useQuery({ queryKey: [...keys.mail, 'thunderbird-app'], queryFn: () => call(api.GET('/v1/mail/thunderbird/app')),
    // Followed while it installs, and while a connected account's Thunderbird is closed.
    refetchInterval: (q) => (q.state.data?.installing ? 2000 : connected && q.state.data?.installed && !q.state.data.running ? 5000 : false) });
  const found = useQuery({ queryKey: [...keys.mail, 'thunderbird'], queryFn: () => call(api.GET('/v1/mail/thunderbird')),
    refetchInterval: (q) => (opened && !q.state.data?.some((a) => !a.connected) ? 3000 : false) });
  const done = () => Promise.all([client.invalidateQueries({ queryKey: keys.mail }), client.invalidateQueries({ queryKey: keys.workspaces })]);
  const install = useMutation({ mutationFn: () => call(api.POST('/v1/mail/thunderbird/install', { body: { language: lang } })), onSuccess: done });
  // Opened to add an account, the page waits for it; opened only to run, it does not.
  const open = useMutation({ mutationFn: (_adding: boolean) => call(api.POST('/v1/mail/thunderbird/open')),
    onSuccess: (said, adding) => { if (adding) setOpened(true); client.setQueryData([...keys.mail, 'thunderbird-app'], said); } });
  const connect = useMutation({
    mutationFn: (directory: string) => call(api.POST('/v1/mail/thunderbird', { body: { directory } })),
    onSuccess: () => { setOpened(false); return done(); },
  });
  const state = app.data;
  // The server's reason is English; the page says what happened in its own words, the reason after.
  const error = (state?.error && `${t('mailThunderbirdNotInstalled')} (${state.error})`)
    ?? (install.error && errorText(install.error)) ?? (open.error && errorText(open.error))
    ?? (connect.error && errorText(connect.error));
  return (
    <section className="grid gap-2 rounded-xl border border-line bg-panel p-4" aria-label={t('mailThunderbird')}>
      <h2 className="font-semibold">{t('mailThunderbird')}</h2>
      <p className="text-muted">{t('mailThunderbirdHow')}</p>
      {connected && state?.installed && !state.running && (
        <p role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-warn/30 bg-warn/5 px-3 py-1.5">
          {t('mailThunderbirdClosed')}
          <Button size="sm" onClick={() => open.mutate(false)}>{t('mailThunderbirdStart')}</Button>
        </p>
      )}
      {!state || !found.data ? <Spinner /> : !state.installed ? (
        state.installing
          ? <p role="status" className="flex items-center gap-2 text-muted"><Spinner className="size-3" />{t('mailThunderbirdInstalling')}</p>
          : <div className="flex flex-wrap items-center gap-2">
              <p className="text-muted">{t('mailThunderbirdAbsent')}</p>
              <Button variant="primary" size="sm" onClick={() => install.mutate()}>{t('mailThunderbirdInstall')}</Button>
            </div>
      ) : (
        <>
          {found.data.map((a) => (
            <div key={a.directory} className="flex flex-wrap items-center gap-2">
              <span className="min-w-0 flex-1 truncate">{a.address}</span>
              {a.connected ? <span className="text-muted">{t('mailThunderbirdConnected')}</span>
                : <Button variant="primary" size="sm" busy={connect.isPending && connect.variables === a.directory}
                    onClick={() => connect.mutate(a.directory)}>{t('mailConnect')}</Button>}
            </div>
          ))}
          {opened && !found.data.some((a) => !a.connected)
            ? <p role="status" className="flex items-center gap-2 text-muted"><Spinner className="size-3" />{t('mailThunderbirdWaiting')}</p>
            : found.data.length === 0 && <p className="text-muted">{t('mailThunderbirdNone')}</p>}
          <div><Button size="sm" onClick={() => open.mutate(true)}>{t('mailThunderbirdOpen')}</Button></div>
        </>
      )}
      {error && <p role="alert" className="text-danger-fg">{error}</p>}
    </section>
  );
}

function AccountCard({ account }: { account: Account }) {
  const t = useT();
  const client = useQueryClient();
  const [months, setMonths] = useState('12');
  const [leaving, setLeaving] = useState(false);
  const [typed, setTyped] = useState('');
  const [said, setSaid] = useState<string | null>(null);
  const act = async (run: () => Promise<unknown>) => {
    setSaid(null);
    try {
      await run();
      await Promise.all([client.invalidateQueries({ queryKey: keys.mail }), client.invalidateQueries({ queryKey: keys.workspaces })]);
    } catch (error) {
      setSaid(errorText(error));
    }
  };
  const read = (since: string | null) => act(async () => {
    client.setQueryData(keys.build, await call(api.POST('/v1/mail/accounts/{account}/read', { params: { path: { account: account.id } }, body: { since } })));
  });
  const earlier = () => act(async () => {
    client.setQueryData(keys.build, await call(api.POST('/v1/mail/accounts/{account}/earlier', { params: { path: { account: account.id } } })));
  });
  const leave = (workspace: 'delete' | 'keep') => act(() => call(api.DELETE('/v1/mail/accounts/{account}', {
    params: { path: { account: account.id }, query: { workspace } } })));
  const n = Math.max(1, Math.floor(Number(months)) || 1);
  const count = account.count;
  return (
    <section className="grid gap-2 rounded-xl border border-line bg-panel p-4" aria-label={account.address}>
      <h2 className="font-semibold">{account.address}</h2>
      {/* when new mail comes in, and where that is changed */}
      <p className="text-xs text-muted">{t('mailModeIs', account.mode)}{' '}
        <Link to="/manage/watch" className="text-accent-fg hover:underline">{t('mailModeChange')}</Link></p>
      {account.state === 'counted' && count && (
        <>
          <p data-testid="mail-question">{count.attachment_bytes == null
            ? t('mailCountedGmail', count.messages.toLocaleString('en-US'), count.oldest?.slice(0, 7) ?? '—',
              count.attachments.toLocaleString('en-US'))
            : t('mailCounted', count.messages.toLocaleString('en-US'), count.oldest?.slice(0, 7) ?? '—',
              count.attachments.toLocaleString('en-US'), size(count.attachment_bytes))}</p>
          <div className="flex flex-wrap items-center gap-2">
            <Button variant="primary" onClick={() => read(null)}>{t('mailReadAll')}</Button>
            <Input type="number" min={1} value={months} onChange={(e) => setMonths(e.target.value)}
              aria-label={t('mailMonths')} className="w-16" />
            <Button onClick={() => read(monthsAgo(n))}>{t('mailLastMonths', n)}</Button>
            <Button variant="ghost" onClick={() => leave('delete')}>{t('mailCancel')}</Button>
          </div>
        </>
      )}
      {account.state === 'waiting' && <p role="status" className="flex items-center gap-2 text-muted"><Spinner className="size-3" />{t('mailWaitingThunderbird')}</p>}
      {account.state === 'counting' && <p role="status" className="flex items-center gap-2 text-muted"><Spinner className="size-3" />{t('mailCounting', (account.counting ?? 0).toLocaleString('en-US'))}</p>}
      {account.state === 'reading' && <p role="status" className="flex items-center gap-2 text-muted"><Spinner className="size-3" />{t('mailReading')}</p>}
      {account.state === 'current' && (
        <div className="flex flex-wrap items-center gap-2">
          <p className="text-muted">{t('mailCurrent', account.read_since ?? null)}</p>
          {account.read_since && <Button size="sm" onClick={earlier}>{t('mailEarlier')}</Button>}
        </div>
      )}
      {account.waiting > 0 && <p role="status" className="text-muted">{t('mailWaiting', account.waiting, account.address)}</p>}
      {account.state === 'error' && <p role="alert" className="text-danger-fg">{account.error}</p>}
      {said && <p role="alert" className="text-danger-fg">{said}</p>}
      <div className="flex flex-wrap gap-2">
        {!leaving ? <Button variant="ghost" size="sm" onClick={() => setLeaving(true)}>{t('mailDisconnect')}</Button> : (
          <>
            <Button size="sm" onClick={() => leave('keep')}>{t('mailDisconnectKeep')}</Button>
            <label className="flex flex-wrap items-center gap-2" htmlFor={`delete-${account.id}`}>{t('mailDeleteType', account.address)}
              <Input id={`delete-${account.id}`} value={typed} onChange={(e) => setTyped(e.target.value)} className="w-56" autoComplete="off" />
            </label>
            <Button variant="danger" size="sm" disabled={typed.trim() !== account.address} onClick={() => leave('delete')}>
              {t('mailDisconnectDelete')}
            </Button>
          </>
        )}
      </div>
    </section>
  );
}
