// Every document a reader can open, in one list: those in the graph first, then those a folder
// brought that are not in it (still being read, or failed). Each says where it stands and when
// its file was last changed, like a folder listing.
import { useQueryClient } from '@tanstack/react-query';
import { AlertTriangle, ChevronRight, CornerDownRight, ExternalLink, FileSearch, RotateCw, Search, TimerReset, X } from 'lucide-react';
import { toast } from 'sonner';
import { useDeferredValue, useMemo, useState } from 'react';
import { Link } from 'react-router-dom';
import { api, call, READING, type LibraryItem } from '../../api/client';
import { FileIcon } from '../../components/docs';
import { Versions } from '../../components/Versions';
import { Badge, Button, Empty, Input, Skeleton } from '../../components/ui';
import { changedAt, shownName, stem } from '../../lib/format';
import { useLang, useT, type WordKey } from '../../lib/i18n';
import { keys, useDocPath, useShownLibrary, useWatch, useWorkspaces } from '../../lib/queries';
import { watching } from '../../lib/watch';
import { FolderDrop } from '../upload/FolderDrop';
import { UngroupVersion } from './UngroupVersion';
import { PageHeader } from './ManageLayout';
import { mailTree } from '../../lib/mailTree';

/** How many documents rows stand for: a family's row stands for each of its files. */
const documentsIn = (rows: LibraryItem[]) => rows.reduce((n, i) => n + 1 + (i.versions?.length ?? 0), 0);

function stateOf(item: LibraryItem): { word: WordKey; tone: 'accent' | 'ok' | 'danger' | 'neutral' } {
  if (READING.includes(item.state)) return { word: 'stateReading', tone: 'accent' };
  if (item.in_space) return { word: 'stateInGraph', tone: 'ok' };
  if (item.state === 'queued') return { word: 'stateQueued', tone: 'accent' }; // read, put in its turn
  if (item.state === 'error') return { word: 'stateFailed', tone: 'danger' };
  if (item.state === 'cancelled') return { word: 'stateCancelled', tone: 'neutral' };
  if (item.state === 'done') return { word: 'stateOutside', tone: 'neutral' };
  return { word: 'stateWaiting', tone: 'neutral' };
}

/** Where a row opens: a graph document by its id, a file only the server holds by the file's. */
const docLink = (item: LibraryItem, docPath: (id: string, workspace?: string | null) => string) =>
  item.in_space ? docPath(item.document_id!, item.workspace) : `/manage/docs/${item.file_id}?demo=1`;

/** A document read but not in the graph -- failed, or passed over by a cancel: read again, or
 * taken off the list. */
function OutsideActions({ item }: { item: LibraryItem }) {
  const t = useT();
  const client = useQueryClient();
  const again = async () => {
    try {
      client.setQueryData(keys.build, await call(api.POST('/v1/jobs/build', { body: { files: [item.file_id!], embed: true } })));
      client.invalidateQueries({ queryKey: keys.library });
    } catch (error) { toast.error(t('cannotBuild'), { description: (error as Error).message }); }
  };
  const remove = async () => {
    try {
      await call(api.DELETE('/v1/files/{file_id}', { params: { path: { file_id: item.file_id! } } }));
      toast(t('removed', shownName(item.name)));
      client.invalidateQueries({ queryKey: keys.library });
    } catch (error) { toast.error(t('deleteFailed'), { description: (error as Error).message }); }
  };
  return (
    <span className="flex gap-0.5">
      <Button variant="ghost" size="icon-sm" aria-label={t('readAgain')} title={t('readAgain')} onClick={again}><RotateCw className="size-3.5" /></Button>
      <Button variant="ghost" size="icon-sm" aria-label={t('removeFromList')} title={t('removeFromList')} onClick={remove}><X className="size-3.5" /></Button>
    </span>
  );
}

export function LibraryPage() {
  const t = useT();
  const { lang } = useLang();
  const { data, isPending, isError, error } = useShownLibrary();
  const docPath = useDocPath();
  const names = new Map((useWorkspaces().data?.items ?? []).map((w) => [w.id, w.name]));
  const watched = watching(useWatch().data ?? []);
  const [filter, setFilter] = useState('');
  // Typing stays quick over thousands of rows: the list follows the filter when it can.
  const deferred = useDeferredValue(filter);
  const items = useMemo(() => {
    const f = deferred.trim().toLowerCase();
    // a family's row is found by any of its files' names
    return (data?.items ?? []).filter((i) => !f || [i.name, ...(i.versions ?? []).map((v) => v.file)].some((n) => n.toLowerCase().includes(f)));
  }, [data, deferred]);
  const groups = [
    { title: t('groupSpace'), rows: items.filter((i) => i.in_space) },
    { title: t('groupOutside'), rows: items.filter((i) => !i.in_space) },
  ].filter((g) => g.rows.length);

  return (
    <div>
      <PageHeader title={t('library')} description={data ? t('libraryCount', documentsIn(data.items.filter((i) => i.in_space)), data.items.filter((i) => !i.in_space).length) : undefined}
        actions={<>
          {watched && (
            <Link to="/manage/watch" className="flex h-8 items-center gap-1.5 rounded-md border border-line px-2.5 text-xs text-muted hover:bg-hover hover:text-fg" data-testid="watch-badge">
              <TimerReset className="size-3.5" />{t('watchBadge', watched.changed, watched.next, watched.unreadable)}
            </Link>
          )}
          <div className="relative w-64">
            <Search className="pointer-events-none absolute top-2 left-2.5 size-4 text-faint" />
            <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder={t('findByName')} aria-label={t('findByName')} className="pl-8" />
          </div>
        </>} />
      <div className="p-6">
        {data && !data.space_ok && (
          <div className="mb-4 flex items-center gap-2 rounded-lg border border-warn/40 bg-warn/10 px-3 py-2 text-sm"><AlertTriangle className="size-4 text-warn" />{t('dbUnreachable')}</div>
        )}
        {isPending ? (
          <div className="space-y-2">{[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-10" />)}</div>
        ) : isError ? (
          <Empty icon={<AlertTriangle className="size-5" />} title={t('dbUnreachable')}>{(error as Error).message}</Empty>
        ) : !data?.items.length ? (
          <FolderDrop large />
        ) : !items.length ? (
          <Empty icon={<FileSearch className="size-5" />} title={t('noMatch')} />
        ) : (
          groups.map((g) => (
            <section key={g.title} className="mb-6">
              <h2 className="mb-2 text-xs font-medium tracking-wide text-faint uppercase">{g.title} · {documentsIn(g.rows)}</h2>
              <div className="overflow-hidden rounded-xl border border-line bg-panel">
                <div className="grid grid-cols-[minmax(0,1fr)_100px_120px_40px] gap-2 border-b border-line bg-subtle px-3 py-2 text-2xs font-medium text-faint uppercase max-sm:hidden">
                  <span>{t('colName')}</span><span>{t('colState')}</span><span>{t('colModified')}</span><span />
                </div>
                <ul className="divide-y divide-line">
                  {mailTree(g.rows).map(({ item, depth }) => {
                    const state = stateOf(item);
                    return (
                      <li key={`${item.workspace ?? ''}:${item.document_id ?? item.file_id}`} style={{ contentVisibility: 'auto', containIntrinsicSize: 'auto 41px' }} className="group grid grid-cols-[minmax(0,1fr)_100px_120px_40px] items-center gap-2 px-3 py-2 hover:bg-hover max-sm:grid-cols-[minmax(0,1fr)_auto]">
                        <Link to={docLink(item, docPath)} className="flex min-w-0 items-center gap-2" style={depth ? { paddingLeft: `${(depth - 1) * 1.25}rem` } : undefined}>
                          {/* a reply under its conversation's first message, an attachment under its mail */}
                          {depth > 0 && <CornerDownRight className="size-3.5 shrink-0 text-faint" aria-hidden />}
                          <FileIcon file={item.name} />
                          <span className="truncate text-sm font-medium" title={shownName(item.name)}>{stem(item.name)}</span>
                          <span className="shrink-0 font-mono text-2xs text-faint uppercase">{item.format}</span>
                          {item.workspace && <span className="shrink-0 truncate rounded bg-subtle px-1.5 text-2xs text-muted" data-testid="row-workspace">{names.get(item.workspace) ?? item.workspace}</span>}
                        </Link>
                        <span title={item.in_space ? undefined : t('outsideTip')}><Badge tone={state.tone}>{t(state.word)}</Badge></span>
                        <span className="text-xs text-muted max-sm:hidden" title={changedAt(item.modified, lang, true)}>{changedAt(item.modified, lang)}</span>
                        <span className="flex items-center justify-end gap-1 max-sm:hidden">
                          {item.web_url && (
                            <a href={item.web_url} target="_blank" rel="noreferrer" className="text-faint hover:text-fg" aria-label={t('openOriginal')} title={t('openOriginal')}>
                              <ExternalLink className="size-4" />
                            </a>
                          )}
                          {/* A row opens its document, whose page is where it is deleted: a bin
                              here sat where every other row offers its details. */}
                          {item.in_space || READING.includes(item.state) || item.state === 'queued'
                            ? <Link to={docLink(item, docPath)} className="text-faint hover:text-fg" aria-label={t('openInManage')} title={t('openInManage')}><ChevronRight className="size-4" /></Link>
                            : <OutsideActions item={item} />}
                        </span>
                        {/* a family is one row: its other files fold under it, on a line of their own */}
                        {item.versions?.length ? <div className="col-span-full pl-6"><Versions versions={item.versions} action={(v) => <UngroupVersion version={v} />} /></div> : null}
                      </li>
                    );
                  })}
                </ul>
              </div>
            </section>
          ))
        )}
      </div>
    </div>
  );
}
