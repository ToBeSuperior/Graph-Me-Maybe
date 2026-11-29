// The keys and model the demo runs with, put in here instead of in .env by hand. A key is shown
// only as set or not -- the demo never sends one back -- and a new one is tried before it is kept.
import { useQueryClient } from '@tanstack/react-query';
import { Check, CheckCircle2, Copy, TriangleAlert } from 'lucide-react';
import { useState } from 'react';
import { api, call, errorText } from '../../api/client';
import { Badge, Button, Dialog, DialogContent, Input, Spinner } from '../../components/ui';
import { useT } from '../../lib/i18n';
import { keys, useSearchModels, useSettings, useWorkspaces } from '../../lib/queries';
import { PageHeader } from './ManageLayout';
import { SubscriptionSection } from './SubscriptionSection';

export function SettingsPage() {
  const t = useT();
  const client = useQueryClient();
  const { data } = useSettings();
  const [values, setValues] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [said, setSaid] = useState<{ ok: boolean; text: string } | null>(null);
  const changed = Object.values(values).some((v) => v.trim());
  // The subscription acknowledgement is given only beside the risk it accepts
  // (SubscriptionSection), never typed into a raw field.
  const fields = (data?.fields ?? []).filter((f) => f.env !== 'GRAPHME_SUBSCRIPTION_ACCEPTED');
  // A provider chosen here reads its own key: shown at once, so the switch and the key are one
  // save -- otherwise a Claude key had no field until a save without it went through.
  const keyFields = fields.flatMap((f) => {
    const env = f.choices?.[values[f.env] || f.value || ''];
    return env && !fields.some((g) => g.env === env)
      ? [{ env, secret: true, set: false, value: null, hint: null, choices: null }] : [];
  });
  // Who answers and who embeds come first, then the keys they read, each saying what for.
  const chosen = (env: string) => {
    const f = fields.find((g) => g.env === env);
    return f?.choices?.[values[env] || f.value || ''];
  };
  const roles = (env: string) => [
    ...(chosen('GRAPHME_PROVIDER') === env ? [t('keyForChat')] : []),
    ...(chosen('GRAPHME_EMBEDDING_PROVIDER') === env ? [t('keyForSearch')] : []),
  ];
  const ordered = [...fields.filter((f) => f.choices), ...keyFields,
    ...fields.filter((f) => !f.choices)];
  const advancedChanged = ordered.some((f) => !f.secret && values[f.env] !== undefined);
  const choose = (env: string, value: string, current: string | null | undefined) => {
    const next = { ...values };
    if (value === current) delete next[env]; else next[env] = value;
    setValues(next);
  };

  const field = (f: (typeof ordered)[number]) => (
    <label key={f.env} className="grid gap-1">
      <span className="flex items-baseline gap-2 text-sm font-medium">
        {t('settingName', f.env)}
        {roles(f.env).map((role) => <span key={role} className="rounded bg-accent/10 px-1.5 text-2xs font-normal text-accent">{role}</span>)}
        {f.secret && <span className="text-xs font-normal text-muted">{f.set ? t('keySet', f.hint ?? null) : t('keyUnset')}</span>}
      </span>
      {f.choices ? (
        <select
          className="h-8 w-full rounded-md border border-line bg-panel px-2 text-sm text-fg focus:border-accent focus:outline-none focus:ring-2 focus:ring-accent/20"
          value={values[f.env] ?? f.value ?? ''}
          onChange={(e) => choose(f.env, e.target.value, f.value)}
        >
          {Object.keys(f.choices).map((name) => <option key={name} value={name}>{name}</option>)}
        </select>
      ) : (
        <Input
          type={f.secret ? 'password' : 'text'} spellCheck={false}
          autoComplete={f.secret ? 'new-password' : 'off'}
          placeholder={f.secret ? (f.set ? t('keyReplace') : f.env) : (f.value ?? f.env)}
          value={values[f.env] ?? ''}
          onChange={(e) => setValues({ ...values, [f.env]: e.target.value })}
        />
      )}
      <span className="text-xs leading-5 text-faint">{t('settingNote', f.env)} <code>{f.env}</code></span>
    </label>
  );

  const save = async () => {
    setSaving(true);
    setSaid(null);
    try {
      const now = await call(api.PUT('/v1/settings', { body: { values } }));
      client.setQueryData(keys.settings, now);
      setValues({});
      setSaid({ ok: true, text: t('settingsSaved') });
    } catch (error) {
      setSaid({ ok: false, text: errorText(error) });
    } finally {
      setSaving(false);
    }
  };

  return (
    <div>
      <PageHeader title={t('keysTitle')} description={t('keysBody')} />
      <div className="grid max-w-2xl gap-5 p-6">
        {data && (data.problems.length ? (
          <ul className="space-y-1 rounded-lg border border-warn/30 bg-warn/5 p-3 text-sm" aria-label={t('notReady')}>
            {data.problems.map((p) => (
              <li key={p} className="flex gap-2"><TriangleAlert className="mt-0.5 size-4 shrink-0 text-warn" />{p}</li>
            ))}
          </ul>
        ) : (
          <p className="flex items-center gap-2 text-sm text-muted"><CheckCircle2 className="size-4 text-ok" />{t('settingsReady')}</p>
        ))}
        <SearchModels />
        <McpClients />
        <form className="grid gap-4" autoComplete="off" onSubmit={(e) => { e.preventDefault(); void save(); }}>
          {ordered.filter((f) => f.secret).map(field)}
          {/* Who answers, its address and model, and what else the server can take: kept out of
              the way of the keys a first start asks for. Opened by itself while one is changed. */}
          <details className="rounded-lg border border-line p-3" open={advancedChanged}>
            <summary className="cursor-pointer text-sm font-medium text-muted hover:text-fg">{t('advancedSettings')}</summary>
            <div className="mt-4 grid gap-4">{ordered.filter((f) => !f.secret).map(field)}</div>
          </details>
          <SubscriptionSection />
          <div className="flex items-center gap-3">
            <Button type="submit" variant="primary" disabled={!changed || saving}>
              {saving && <Spinner className="size-3.5" />}{t('saveSettings')}
            </Button>
            {said && <span role="status" className={said.ok ? 'text-sm text-ok' : 'text-sm text-danger-fg'}>{said.text}</span>}
          </div>
        </form>
      </div>
    </div>
  );
}

/** The search models run on this machine: the one in use is chosen here and saved at once; each
 * says whether it is installed, is installed or removed here -- never the one in use. */
function SearchModels() {
  const t = useT();
  const client = useQueryClient();
  const { data: models } = useSearchModels();
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const act = async (name: string, work: () => Promise<unknown>) => {
    setBusy(name);
    setError(null);
    try {
      const now = await work();
      if (Array.isArray(now)) client.setQueryData(keys.searchModels, now);
      else client.setQueryData(keys.settings, now);
      await client.invalidateQueries({ queryKey: keys.searchModels });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(null);
    }
  };
  const choose = (name: string) => {
    // Shown chosen at once; the list asked again after the save says what the server did.
    client.setQueryData(keys.searchModels, models?.map((m) => ({ ...m, chosen: m.name === name })));
    return act(name, () => call(api.PUT('/v1/settings', {
      body: { values: { GRAPHME_EMBEDDING_PROVIDER: name } } })));
  };
  const install = (name: string) => act(name, () => call(api.POST('/v1/search-models/{name}/install', {
    params: { path: { name } } })));
  const remove = (name: string) => act(name, () => call(api.DELETE('/v1/search-models/{name}', {
    params: { path: { name } } })));
  if (!models?.length) return null;
  return (
    <section className="grid gap-2" aria-labelledby="search-model-title">
      <h2 id="search-model-title" className="text-sm font-medium">{t('searchModelTitle')}</h2>
      <p className="text-xs leading-5 text-faint">{t('searchModelBody')}</p>
      <div role="radiogroup" aria-labelledby="search-model-title" className="grid gap-2">
        {models.map((m) => (
          <div key={m.name} data-testid={`search-model-${m.name}`}
            className="flex items-center gap-3 rounded-lg border border-line bg-panel px-3 py-2">
            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-3">
              <input type="radio" name="search-model" className="accent-[var(--accent)]"
                checked={m.chosen} disabled={busy !== null} onChange={() => void choose(m.name)}
                aria-label={`${t('searchModelName', m.name)} · ${m.model}`} />
              <span className="min-w-0">
                <span className="block text-sm font-medium">
                  {t('searchModelName', m.name)} <span className="font-normal text-muted">· {m.model} · {Math.round(m.size / 1e6)}MB</span>
                </span>
                <span className="block text-xs text-faint">{t('searchModelNote', m.name)}</span>
              </span>
            </label>
            {m.chosen && <Badge tone="accent">{t('modelInUse')}</Badge>}
            {m.fetching ? (
              <span className="flex items-center gap-1.5 text-xs text-muted">
                <Spinner className="size-3" />
                {t('modelInstalling', m.fetching.total ? Math.floor((100 * m.fetching.done) / m.fetching.total) : 0)}
              </span>
            ) : m.installed ? (
              <span className="flex items-center gap-2 text-xs text-ok">
                <CheckCircle2 className="size-3.5" />{t('modelInstalled')}
                {!m.chosen && <Button size="sm" variant="ghost" disabled={busy !== null} onClick={() => void remove(m.name)}>{t('removeModel')}</Button>}
              </span>
            ) : (
              <span className="flex items-center gap-2 text-xs text-muted">
                {t('modelNotInstalled')}
                <Button size="sm" variant="secondary" disabled={busy !== null} onClick={() => void install(m.name)}>{t('installModel')}</Button>
              </span>
            )}
          </div>
        ))}
      </div>
      {(error || models.some((m) => m.error)) && (
        <p role="alert" className="text-xs text-danger-fg">{error ?? models.find((m) => m.error)?.error}</p>
      )}
    </section>
  );
}

const MCP_COMMAND = 'claude mcp add graph-me-maybe -- graphme mcp';
const NOTICED = 'graphme.mcpNoticed';
const noticed = () => { try { return localStorage.getItem(NOTICED) === '1'; } catch { return false; } };

/** What an MCP client is connected with, and which workspaces it may read: each off until
 * switched on here. The first switch on waits for the notice that what a client takes goes to
 * its model; said once, it is not said again. */
function McpClients() {
  const t = useT();
  const client = useQueryClient();
  const { data } = useWorkspaces();
  const [copied, setCopied] = useState(false);
  const [asking, setAsking] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  if (!data?.available || !data.items) return null;
  const act = async (work: () => Promise<unknown>) => {
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(errorText(e));
    }
    await client.invalidateQueries({ queryKey: keys.workspaces });
  };
  const allow = (workspace: string, mcp: boolean) => act(() => call(api.PATCH('/v1/workspaces/{workspace}', {
    params: { path: { workspace } }, body: { mcp } })));
  const allowAll = (enabled: boolean) => act(() => call(api.PUT('/v1/mcp', { body: { enabled } })));
  const allowChanges = (changes: boolean) => act(() => call(api.PUT('/v1/mcp', { body: { changes } })));
  const copy = async () => {
    await navigator.clipboard.writeText(MCP_COMMAND);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 2000);
  };
  return (
    <section className="grid gap-2" aria-labelledby="mcp-title">
      <h2 id="mcp-title" className="text-sm font-medium">{t('mcpTitle')}</h2>
      <p className="text-xs leading-5 text-faint">{t('mcpBody')}</p>
      <div className="flex items-center gap-2 rounded-lg border border-line bg-panel px-3 py-2">
        <code className="min-w-0 flex-1 truncate text-xs">{MCP_COMMAND}</code>
        <Button size="sm" variant="secondary" onClick={() => void copy()}>
          {copied ? <Check className="size-3.5" /> : <Copy className="size-3.5" />}{copied ? t('mcpCopied') : t('mcpCopy')}
        </Button>
      </div>
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" className="accent-[var(--accent)]" checked={data.mcp_enabled}
          onChange={(e) => void allowAll(e.target.checked)} />
        {t('mcpAllowed')} <span className="text-xs text-faint">{t('mcpAllowedNote')}</span>
      </label>
      <fieldset className="grid gap-1 rounded-lg border border-line p-3" disabled={!data.mcp_enabled}>
        <legend className="px-1 text-xs text-muted">{t('mcpWorkspaces')}</legend>
        {data.items.map((w) => (
          <label key={w.id} className="flex items-center gap-2 text-sm">
            <input type="checkbox" className="accent-[var(--accent)]" checked={w.mcp}
              onChange={(e) => {
                if (!e.target.checked) void allow(w.id, false);
                else if (noticed()) void allow(w.id, true);
                else setAsking(w.id);
              }} />
            {w.name}
          </label>
        ))}
      </fieldset>
      <label className="flex items-start gap-2 text-sm">
        <input type="checkbox" className="mt-1 accent-[var(--accent)]" checked={data.mcp_changes}
          disabled={!data.mcp_enabled} onChange={(e) => void allowChanges(e.target.checked)} />
        <span>{t('mcpChanges')} <span className="block text-xs text-faint">{t('mcpChangesNote')}</span></span>
      </label>
      {error && <p role="alert" className="text-xs text-danger-fg">{error}</p>}
      <Dialog open={asking !== null} onOpenChange={(on) => { if (!on) setAsking(null); }}>
        <DialogContent title={t('mcpNoticeTitle')} description={t('mcpNoticeBody')} closeLabel={t('close')}>
          <div className="flex justify-end gap-2">
            <Button onClick={() => setAsking(null)}>{t('cancel')}</Button>
            <Button variant="primary" onClick={() => {
              const w = asking;
              setAsking(null);
              try { localStorage.setItem(NOTICED, '1'); } catch { /* said again next time */ }
              if (w) void allow(w, true);
            }}>
              {t('mcpNoticeOk')}
            </Button>
          </div>
        </DialogContent>
      </Dialog>
    </section>
  );
}
