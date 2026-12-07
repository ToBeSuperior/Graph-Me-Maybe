// What the app asks the server, in one place: each answer cached under its key, the build
// followed while it runs, and everything that depends on the graph asked again when the graph
// changes (a build ends, a document is deleted, the graph is reset).
import { useQuery, useQueryClient, type QueryClient } from '@tanstack/react-query';
import { useEffect, useRef } from 'react';
import { api, call, isBuilding, isWaiting, lastBuild, retryDelay, retrying, type BuildState } from '../api/client';

export const keys = {
  build: ['build'] as const,
  library: ['library'] as const,
  map: ['map'] as const,
  threads: ['threads'] as const,
  thread: (id: string) => ['thread', id] as const,
  document: (id: string, workspace?: string | null) => ['document', id, ...(workspace ? [workspace] : [])] as const,
  pagesOf: (id: string, workspace?: string | null) => ['pagesOf', id, ...(workspace ? [workspace] : [])] as const,
  sheets: (doc: string) => ['sheets', doc] as const,
  demoGraph: (doc: string) => ['demoGraph', doc] as const,
  boxes: (doc: string) => ['boxes', doc] as const,
  exportJob: ['export'] as const,
  settings: ['settings'] as const,
  searchModels: ['searchModels'] as const,
  subscription: ['subscription'] as const,
  workspaces: ['workspaces'] as const,
  mail: ['mail'] as const,
  watch: ['watch'] as const,
  watchFolders: ['watchFolders'] as const,
};

/** The graph changed: what is drawn from it is asked again. A conversation's turns are not: each
 * keeps the fingerprint of the graph it was asked of, and says when that is not the graph now. */
export function graphChanged(client: QueryClient) {
  for (const key of [keys.library, keys.map, ['document'], ['pagesOf'], ['desktopDriveUsage']]) {
    client.invalidateQueries({ queryKey: key });
  }
}

/** The graph emptied: no build to show, and everything drawn from the graph asked again. The
 * build's answer is emptied, not removed: removed, the app-wide follower lost it, and the next
 * build ended unseen -- the map stayed at zero. */
export function graphReset(client: QueryClient) {
  client.setQueryData(keys.build, null);
  graphChanged(client);
}

/** Every query's: an answer kept until the graph changes (`graphChanged` says when); a failure
 * asked again once -- or, while the server says to wait (the graph DB starting), every three
 * seconds until it answers. */
export const queryDefaults = {
  staleTime: Infinity, retry: retrying, retryDelay, refetchOnWindowFocus: false,
  refetchInterval: (query: { state: { error: unknown } }) => (isWaiting(query.state.error) ? 3000 : false),
} as const;

/** What the graph holds is asked again whenever its page is opened or the window comes back:
 * the command line (`graphme build-graph`) changes the graph without the page knowing. */
/** Not a workspace of its own: a conversation in it asks every workspace at once. */
export const UNIVERSE = 'universe';

const fresh = { refetchOnMount: 'always', refetchOnWindowFocus: 'always' } as const;

export const libraryOptions = { queryKey: keys.library, queryFn: () => call(api.GET('/v1/documents')), ...fresh };
export const useLibrary = () => useQuery(libraryOptions);

/** One document's graph: its outline, passages and pages. */
export const useDocumentGraph = (id: string, workspace?: string | null) => useQuery({
  queryKey: keys.document(id, workspace),
  queryFn: () => call(api.GET('/v1/documents/{document_id}/graph', { params: { path: { document_id: id }, query: workspace ? { workspace } : {} } })),
});

/** The keys and model the server runs with, what keeps it from running, and whether it has
 * the demo's samples. */
export const useSettings = () =>
  useQuery({ queryKey: keys.settings, queryFn: () => call(api.GET('/v1/settings')), retry: false });

export const corpusMapOptions = { queryKey: keys.map, queryFn: () => call(api.GET('/v1/graph/map')), ...fresh };
export const useCorpusMap = () => useQuery(corpusMapOptions);

/** The library and the map the manage pages show: every workspace's while the universe is open,
 * each document naming its workspace; the open one's otherwise. */
// The open one's share the plain query's cache (`keys.map`, `keys.library`): one request, one state.
export const useShownLibrary = () => {
  const every = !!useWorkspaces().data?.universe;
  return useQuery({ queryKey: (every ? [...keys.library, 'every'] : keys.library) as readonly string[], queryFn: () => call(api.GET('/v1/documents', { params: { query: { every } } })), ...fresh });
};
export const useShownMap = () => {
  const every = !!useWorkspaces().data?.universe;
  return useQuery({ queryKey: (every ? [...keys.map, 'every'] : keys.map) as readonly string[], queryFn: () => call(api.GET('/v1/graph/map', { params: { query: { every } } })), ...fresh });
};

/** Where a document of the graph opens: `?workspace=` when it is not in the open one. */
export const useDocPath = () => {
  const active = useWorkspaces().data?.active;
  return (id: string, workspace?: string | null) =>
    `/manage/docs/${encodeURIComponent(id)}${workspace && workspace !== active ? `?workspace=${encodeURIComponent(workspace)}` : ''}`;
};
/** Another workspace's graph map (read beside the one open); nothing asked for when none. */
export const useWorkspaceMap = (workspace?: string | null) => useQuery({
  queryKey: [...keys.map, workspace ?? ''] as const,
  enabled: !!workspace,
  queryFn: () => call(api.GET('/v1/graph/map', { params: { query: { workspace: workspace! } } })),
  ...fresh,
});

/** Where the newest build stands -- null before the first -- asked every two seconds while it
 * runs. */
export const useBuild = () =>
  useQuery({
    queryKey: keys.build,
    queryFn: async () => lastBuild(await call(api.GET('/v1/jobs'))),
    refetchInterval: (q) => (isBuilding(q.state.data) ? 2000 : false),
    retry: false,
  });

/** The build followed, once for the whole app: the graph's answers asked again the moment it
 * ends, and `onEnd` told how it ended. */
export function useBuildFollower(onEnd: (build: BuildState) => void) {
  const client = useQueryClient();
  const query = useBuild();
  const was = useRef<string | undefined>(undefined);
  const ended = useRef(onEnd);
  ended.current = onEnd;
  useEffect(() => {
    const state = query.data?.state;
    if (was.current && isBuilding({ state: was.current } as BuildState) && state && !isBuilding(query.data)) {
      graphChanged(client);
      ended.current(query.data!);
    }
    // While it runs the library grows document by document.
    if (isBuilding(query.data)) client.invalidateQueries({ queryKey: keys.library });
    was.current = state;
  }, [query.data, client]);
}

/** The search models this machine runs, asked again every second while one is being fetched. */
export const useSearchModels = () =>
  useQuery({
    queryKey: keys.searchModels,
    queryFn: () => call(api.GET('/v1/search-models')),
    refetchInterval: (query) => (query.state.data?.some((m) => m.fetching) ? 1000 : false),
  });

/** The subscription accounts' program: asked again every second while it is fetched or a sign-in runs. */
export const useSubscription = () =>
  useQuery({
    queryKey: keys.subscription,
    queryFn: () => call(api.GET('/v1/subscription')),
    refetchInterval: (query) => (query.state.data?.fetching || query.state.data?.signing_in ? 1000 : false),
  });

/** How often the workspaces are asked again while the page shows. */
const WORKSPACES_EVERY = 5000;

/** The graphs kept apart, the one open and whether MCP may read them; `available` false on a
 * server with its own graph DB. Asked again when the window comes back and every few seconds
 * while it shows: the icon's menu and an MCP client change them without the page knowing, and
 * the switch here stayed on after the menu had turned MCP off. */
export const workspacesOptions = {
  queryKey: keys.workspaces, queryFn: () => call(api.GET('/v1/workspaces')), ...fresh,
  refetchInterval: (query: { state: { error: unknown } }) =>
    (isWaiting(query.state.error) ? 3000 : WORKSPACES_EVERY),
};
export const useWorkspaces = () => useQuery(workspacesOptions);

/** Another workspace open than the one the page last saw: every answer drawn from the last
 * graph is gone, the list of workspaces aside -- as when the page opens one itself. True when
 * it was another. */
export function workspaceOpened(client: QueryClient, seen: string | null, active: string | null): boolean {
  if (!seen || !active || seen === active) return false;
  void client.resetQueries({ predicate: (q) => q.queryKey[0] !== keys.workspaces[0] });
  return true;
}

/** A workspace opened elsewhere (an MCP client, the command line) is followed: the header named
 * the old one and counted its documents while the list showed the new one's. */
export function useWorkspaceFollower() {
  const client = useQueryClient();
  const { data } = useWorkspaces();
  const seen = useRef<string | null>(null);
  const active = data?.active ?? null;
  useEffect(() => {
    workspaceOpened(client, seen.current, active);
    if (active) seen.current = active;
  }, [client, active]);
}

/** Whether the workspace open reads a mailbox only: no folder, drive or upload is offered in it. */
export function useMailWorkspace() {
  const { data } = useWorkspaces();
  return data?.items?.find((i) => i.id === data.active)?.kind === 'mail';
}

/** The conversations kept for the workspace open, the latest changed first. */
export const threadsOptions = { queryKey: keys.threads, queryFn: () => call(api.GET('/v1/threads')), ...fresh };
export const useThreads = () => useQuery(threadsOptions);
/** Every workspace's conversations and the universe's, each naming its workspace. */
export const useAllThreads = () => useQuery({
  queryKey: [...keys.threads, 'every'] as const,
  queryFn: () => call(api.GET('/v1/threads', { params: { query: { every: true } } })), ...fresh,
});

/** One conversation and its turns. */
export const threadOptions = (id: string) => ({
  queryKey: keys.thread(id),
  queryFn: () => call(api.GET('/v1/threads/{thread_id}', { params: { path: { thread_id: id } } })),
  retry: false,
  ...fresh,
});
export const useThread = (id: string) => useQuery(threadOptions(id));

/** The targets chosen to build by themselves and every mail account, asked again each minute:
 * what changed is counted by the server as it looks. */
export const useWatch = () => useQuery({
  queryKey: keys.watch, queryFn: () => call(api.GET('/v1/watch')), refetchInterval: 60_000, ...fresh,
});

/** The folders the open workspace was built from: the only folders a target can be. */
export const useWatchFolders = () => useQuery({
  queryKey: keys.watchFolders, queryFn: () => call(api.GET('/v1/watch/folders')), ...fresh,
});
