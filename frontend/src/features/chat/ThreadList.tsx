// Every workspace's conversations, wherever they are listed -- the chat's side column, under the
// home page's box, or (with no room for a column) a menu: the universe's first, then each
// workspace's, each group its latest few with the rest a menu away. Each is opened at its
// address (`/c/<id>`, the small window's own) and deleted from here.
import { useQueryClient } from '@tanstack/react-query';
import { MessagesSquare, MessageSquare, Plus, X } from 'lucide-react';
import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { toast } from 'sonner';
import { api, call, errorText } from '../../api/client';
import { Button, Menu, MenuContent, MenuItem, MenuLabel, MenuTrigger } from '../../components/ui';
import { cn } from '../../lib/format';
import { useT } from '../../lib/i18n';
import { keys, UNIVERSE, useAllThreads, useWorkspaces } from '../../lib/queries';

function useForget(current?: string) {
  const t = useT();
  const client = useQueryClient();
  const navigate = useNavigate();
  return async (id: string) => {
    try {
      await call(api.DELETE('/v1/threads/{thread_id}', { params: { path: { thread_id: id } } }));
      client.removeQueries({ queryKey: keys.thread(id) });
      await client.invalidateQueries({ queryKey: keys.threads });
      if (id === current) navigate('/');
    } catch (error) {
      toast.error(t('cannotForget'), { description: errorText(error) });
    }
  };
}

/** How many of a group's conversations are listed before the rest go behind "…". */
const SHOWN = 5;

interface Group { id: string; name: string; threads: { id: string; title: string }[] }

/** The conversations by workspace: the universe's first, then each workspace's in its order;
 * a workspace with none is left out. */
function useGroups(): Group[] {
  const t = useT();
  const { data } = useAllThreads();
  const workspaces = useWorkspaces().data?.items ?? [];
  const order = [{ id: UNIVERSE, name: t('universe') }, ...workspaces.map((w) => ({ id: w.id, name: w.name }))];
  return order.map((w) => ({ ...w, threads: (data ?? []).filter((th) => th.workspace === w.id) }))
    .filter((g) => g.threads.length);
}

export function ThreadList({ current, roomy = false, to = (id) => `/c/${id}` }: {
  current?: string; roomy?: boolean; to?: (id: string) => string;
}) {
  const t = useT();
  const navigate = useNavigate();
  const groups = useGroups();
  const forget = useForget(current);
  const row = (thread: { id: string; title: string }) => {
    const on = thread.id === current;
    return (
      <li key={thread.id} className={cn('group flex items-center gap-2 rounded-md', roomy && 'rounded-lg px-2', on ? 'bg-active' : 'hover:bg-hover')}>
        {roomy && <MessageSquare className="size-3.5 shrink-0 text-faint" />}
        <Link to={to(thread.id)} title={thread.title} aria-current={on ? 'page' : undefined}
          className={cn('min-w-0 flex-1 truncate text-left text-sm', roomy ? 'py-2' : 'px-2 py-1.5', !roomy && (on ? 'font-medium' : 'text-muted'))}>
          {thread.title || t('untitled')}
        </Link>
        <button aria-label={t('forget')} onClick={() => void forget(thread.id)}
          className="mr-1 rounded p-0.5 text-faint opacity-0 group-hover:opacity-100 focus-visible:opacity-100 hover:text-fg">
          <X className="size-3" />
        </button>
      </li>
    );
  };
  return (
    <div className={roomy ? 'flex flex-col gap-3' : 'min-h-0 flex-1 overflow-y-auto px-2 pb-3'}>
      {groups.map((g) => (
        <section key={g.id} aria-label={g.name} className="border-t border-line pt-1.5 first:border-t-0 first:pt-0">
          <h3 className="truncate px-2 pb-1 text-2xs font-medium tracking-wide text-faint uppercase">{g.name}</h3>
          <ul aria-label={g.name}>{g.threads.slice(0, SHOWN).map(row)}</ul>
          {g.threads.length > SHOWN && (
            <Menu>
              <MenuTrigger asChild>
                <button type="button" className="w-full rounded-md px-2 py-1 text-left text-xs text-faint hover:bg-hover hover:text-fg">
                  {t('recentMore', g.threads.length - SHOWN)}
                </button>
              </MenuTrigger>
              <MenuContent align="start">
                <MenuLabel>{g.name}</MenuLabel>
                {g.threads.slice(SHOWN).map((th) => <MenuItem key={th.id} onSelect={() => navigate(to(th.id))}>{th.title || t('untitled')}</MenuItem>)}
              </MenuContent>
            </Menu>
          )}
        </section>
      ))}
    </div>
  );
}

/** The conversations where there is no side column for them: the narrow screen, the small
 * window. `to` is where one opens; `onNew` begins another. */
export function ThreadMenu({ to = (id) => `/c/${id}`, onNew, small = false }: {
  to?: (id: string) => string; onNew?: () => void; small?: boolean;
}) {
  const t = useT();
  const navigate = useNavigate();
  const groups = useGroups();
  const [open, setOpen] = useState<Set<string>>(new Set());
  return (
    <Menu>
      <MenuTrigger asChild>
        <Button variant={small ? 'ghost' : 'secondary'} size={small ? 'icon-sm' : 'icon'} aria-label={t('recent')} title={t('recent')}>
          <MessagesSquare className={small ? 'size-3.5' : 'size-4'} />
        </Button>
      </MenuTrigger>
      <MenuContent align="start">
        <MenuItem onSelect={onNew ?? (() => navigate('/'))}><Plus className="mr-2 size-3.5" />{t('newQuestion')}</MenuItem>
        {groups.map((g) => {
          const all = open.has(g.id);
          return (
            <div key={g.id} role="group" aria-label={g.name} className="border-t border-line pt-1 mt-1">
              <MenuLabel>{g.name}</MenuLabel>
              {(all ? g.threads : g.threads.slice(0, SHOWN)).map((th) => (
                <MenuItem key={th.id} onSelect={() => navigate(to(th.id))}>{th.title || t('untitled')}</MenuItem>
              ))}
              {!all && g.threads.length > SHOWN && (
                // The rest shown here, the menu kept open.
                <MenuItem onSelect={(e) => { e.preventDefault(); setOpen((s) => new Set(s).add(g.id)); }}>
                  <span className="text-faint">{t('recentMore', g.threads.length - SHOWN)}</span>
                </MenuItem>
              )}
            </div>
          );
        })}
      </MenuContent>
    </Menu>
  );
}
