// The documents of the graph and how they are tied: an arrow from a document to one it cites,
// thicker the more it names it, and a dashed line between documents that say alike things.
// Drawn flat (vis) or as a sky in 3D (`graph/Space3D`, loaded only when asked for). Picking one
// rings every document reached from it and opens its own outline graph beside the map. A space of
// thousands draws its best-linked documents only (the server says how many there are in all).
import { AlertTriangle, X } from 'lucide-react';
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { DataSet, Network, type Edge, type Node } from 'vis-network/standalone';
import { Button, Empty, Skeleton } from '../../components/ui';
import { OutlineGraph } from '../../graph/OutlineGraph';
import { subgraphOf } from '../../graph/bodies';
import { EDGE, INTERACTION, PHYSICS, neoEdge, neoNode, paint, tip, wheelAfterClick } from '../../graph/look';
import { cn, formatOf, shownName, stem } from '../../lib/format';

import { useT } from '../../lib/i18n';
import { useDocPath, useDocumentGraph, useShownMap } from '../../lib/queries';
import { token, useThemeTick } from '../../lib/theme';
import { FolderDrop } from '../upload/FolderDrop';
import { PageHeader } from './ManageLayout';

/** A document's colour on the map is its format's, as its icon is everywhere else. */
// Four colours, one per kind of document: red for PDF, blue for written documents (DOCX, HWP),
// green for sheets, purple for slides; mail is light grey, anything else a darker grey.
const FORMAT_FILL: Record<string, string> = { docx: '#5B9CFF', xlsx: '#3FCF7A', pptx: '#A77BFF', pdf: '#FF5C6C', hwp: '#5B9CFF', hwpx: '#5B9CFF', eml: '#D5DAE3' };
const OTHER_FILL = '#9AA3B5';
const Space3D = lazy(() => import('../../graph/Space3D'));
/** Each format's colour in the 3D sky, as on the legend. */
const PALETTE = { pdf: FORMAT_FILL.pdf, docx: FORMAT_FILL.docx, xlsx: FORMAT_FILL.xlsx, pptx: FORMAT_FILL.pptx, hwp: FORMAT_FILL.hwp, eml: FORMAT_FILL.eml, other: OTHER_FILL };
const NO_PAGES: Record<string, number> = {};

type View = '2d' | '3d';
/** A computer that cannot draw WebGL is shown the flat map only. */
const DRAWS_3D = (() => { try { return !!document.createElement('canvas').getContext('webgl2'); } catch { return false; } })();
const savedView = (): View => {
  if (!DRAWS_3D) return '2d';
  try { return localStorage.getItem('mapView') === '2d' ? '2d' : '3d'; } catch { return '3d'; }
};

export function MapPage() {
  const t = useT();
  const navigate = useNavigate();
  const tick = useThemeTick();
  const { data: map, isPending, isError, error } = useShownMap();
  const docPath = useDocPath();
  const box = useRef<HTMLDivElement>(null);
  const [picked, setPicked] = useState<string | null>(null);
  const [view, setView] = useState<View>(savedView);
  const [turning, setTurning] = useState(true);
  const net = useRef<Network | null>(null);
  /** The map's nodes, held so a pick repaints them in place. */
  const shownNodes = useRef<DataSet<Node> | null>(null);
  const fills = useMemo(() => new Map((map?.documents ?? []).map((d) => [d.id, FORMAT_FILL[formatOf(d.label)] ?? OTHER_FILL])), [map]);
  const names = useMemo(() => new Map((map?.documents ?? []).map((d) => [d.id, shownName(d.label)])), [map]);
  const show = (v: View) => { setView(v); try { localStorage.setItem('mapView', v); } catch { /* storage off */ } };

  useEffect(() => {
    if (!picked) return;
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') setPicked(null); };
    window.addEventListener('keydown', close);
    return () => window.removeEventListener('keydown', close);
  }, [picked]);

  useEffect(() => {
    if (view !== '2d' || !map || !box.current || !map.documents.length) return;
    const nodes: Node[] = map.documents.map((d) => neoNode(d.id, 'Document', stem(d.label), {
      fill: fills.get(d.id) ?? OTHER_FILL,
      title: tip(`${shownName(d.label)}${d.title ? `\n${d.title}` : ''}\n${t('mentions', d.mentions ?? 0)}`) as unknown as string,
      widthConstraint: { minimum: 120, maximum: 120 }, font: { size: 14, color: '#1F2125', face: 'Pretendard Variable' },
    }));
    const edges: Edge[] = [
      ...map.links.map((l) => neoEdge({ from: l.from, to: l.to, title: tip(t('matchedBy', l.matched_by.join(', '))) as unknown as string },
        t('mapCites', l.count), { ...EDGE.SAME_AS, width: 1.5 + Math.min(l.count, 4) * 0.5 })),
      ...map.similar.map((l) => ({ ...neoEdge({ from: l.from, to: l.to, title: tip(t('similarScore', l.score.toFixed(2))) as unknown as string },
        `≈ ${l.score.toFixed(2)}`, EDGE.SIMILAR_TO), arrows: { to: { enabled: false } } })),
    ];
    const dataset = new DataSet<Node>(nodes);
    shownNodes.current = dataset;
    const network = new Network(box.current, { nodes: dataset, edges }, {
      // Documents nothing ties together drift to the edge, as they do in Neo4j's browser.
      physics: { ...PHYSICS, forceAtlas2Based: { ...(PHYSICS as { forceAtlas2Based: object }).forceAtlas2Based, springLength: 150, gravitationalConstant: -90, centralGravity: 0.02 } },
      // The same documents settle in the same places each time the map is drawn.
      // vis's own first placement is slow past a hundred nodes; the forces place them as well.
      interaction: INTERACTION, layout: { improvedLayout: nodes.length < 100, randomSeed: 7 },
    });
    network.once('stabilized', () => network.fit({ animation: { duration: 400, easingFunction: 'easeInOutQuad' } }));
    network.on('click', (p) => setPicked(p.nodes[0] ?? null));
    network.on('doubleClick', (p) => { const d = map.documents.find((x) => x.id === p.nodes[0]); if (d) navigate(docPath(d.id, d.workspace)); });
    net.current = network;
    const unbind = wheelAfterClick(box.current);
    return () => { unbind(); network.destroy(); net.current = null; shownNodes.current = null; };
  }, [map, fills, tick, t, navigate, view, docPath]);

  // The picked document filled, every document reached from it through ties either way ringed.
  useEffect(() => {
    const data = shownNodes.current;
    if (!data || !map) return;
    const tied = subgraphOf(picked, [...map.links, ...map.similar]);
    const ring = token('--accent-9');
    const fill = (id: string) => fills.get(id) ?? OTHER_FILL;
    data.update(data.getIds().map((id) => ({
      id: id as string,
      borderWidth: id === picked || tied.has(id as string) ? 4 : 2,
      color: { background: id === picked ? paint('--accent-6') : fill(id as string), border: id === picked ? ring : tied.has(id as string) ? paint('--rel-similar') : fill(id as string) },
    })));
    // With the drawing's own deps too: drawn again (theme, language, view), it is painted again.
  }, [picked, map, tick, t, fills, view]);

  const pickedDoc = map?.documents.find((d) => d.id === picked);
  const linkCount = map ? map.links.length + map.similar.length : 0;

  return (
    <div className="flex h-full flex-col">
      <PageHeader title={t('mapTitle')}
        description={map ? (map.total > map.documents.length ? t('mapCapped', map.documents.length, map.total) : t('mapSummary', map.total, linkCount)) : undefined} />
      <div className="flex min-h-0 flex-1 flex-col gap-3 p-6">
        {isPending ? <Skeleton className="flex-1" />
          : isError ? <Empty icon={<AlertTriangle className="size-5" />} title={t('dbUnreachable')}>{(error as Error).message}</Empty>
          : !map?.documents.length ? <FolderDrop large />
          : (
            <>
              <div className="flex min-h-[420px] flex-1 gap-3">
                <div className={cn('relative min-w-0 flex-1 overflow-hidden rounded-xl border border-line', view === '3d' ? 'bg-[#00000d]' : 'bg-subtle')}>
                  {view === '2d' ? <div ref={box} className="absolute inset-0" />
                    : (
                      <Suspense fallback={<Skeleton className="absolute inset-0" />}>
                        <Space3D map={map} palette={PALETTE} names={names} picked={picked} onPick={setPicked} turning={turning && !picked} onTouch={() => setTurning(false)} />
                      </Suspense>
                    )}
                  <div className="absolute top-3 right-3 flex items-center gap-2">
                    {view === '3d' && (
                      <button className={cn('h-7 rounded-md px-2.5 text-xs font-medium backdrop-blur', turning ? 'bg-white/15 text-white' : 'bg-white/5 text-white/60 hover:text-white')}
                        aria-pressed={turning} onClick={() => setTurning(!turning)}>{t('mapTurn')}</button>
                    )}
                    <div className={cn('flex rounded-lg p-0.5', view === '3d' ? 'bg-white/10 backdrop-blur' : 'bg-surface')} role="group" aria-label={t('mapView')}>
                      {(['2d', '3d'] as const).map((v) => (
                        <button key={v} aria-pressed={view === v} disabled={v === '3d' && !DRAWS_3D} onClick={() => show(v)}
                          className={cn('h-7 rounded-md px-2.5 font-mono text-xs font-medium uppercase',
                            view === v ? (v === '3d' ? 'bg-white/20 text-white' : 'bg-panel text-fg shadow-sm') : view === '3d' ? 'text-white/60 hover:text-white' : 'text-muted hover:text-fg')}>
                          {v}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
                {pickedDoc && <DocumentBeside key={pickedDoc.id} id={pickedDoc.id} workspace={pickedDoc.workspace ?? null} name={shownName(pickedDoc.label)} title={pickedDoc.title ?? null}
                  fill={fills.get(pickedDoc.id) ?? OTHER_FILL} onClose={() => setPicked(null)} />}
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
                <span className="inline-flex items-center gap-1.5"><i className="inline-block h-0.5 w-5 bg-cites" />{t('legendCites')}</span>
                <span className="inline-flex items-center gap-1.5"><i className="inline-block w-5 border-t-2 border-dashed border-similar" />{t('legendSimilar')}</span>
                {Object.entries(FORMAT_FILL).map(([f, c]) => (
                  <span key={f} className="inline-flex items-center gap-1 font-mono uppercase"><i className="inline-block size-2.5 rounded-full" style={{ background: c }} />{f}</span>
                ))}
                <span className="text-faint">{t(view === '3d' ? 'mapHint3d' : 'mapHint')}</span>
              </div>
            </>
          )}
      </div>
    </div>
  );
}

/** The picked document's own outline graph, opening beside the map as if drawn near. */
function DocumentBeside({ id, workspace, name, title, fill, onClose }: { id: string; workspace: string | null; name: string; title: string | null; fill: string; onClose: () => void }) {
  const t = useT();
  const navigate = useNavigate();
  const docPath = useDocPath();
  const graph = useDocumentGraph(id, workspace);
  return (
    <aside className="planet-in flex w-[46%] min-w-[320px] flex-col gap-3 rounded-xl border border-line bg-panel p-4 shadow-pop">
      <div className="flex items-start gap-3">
        <i className="mt-1 inline-block size-3 shrink-0 rounded-full" style={{ background: fill, boxShadow: `0 0 12px 2px ${fill}` }} />
        <div className="min-w-0 flex-1">
          <div className="truncate text-sm font-semibold">{name}</div>
          {title && <div className="truncate text-xs text-muted">{title}</div>}
        </div>
        <Button size="sm" variant="primary" onClick={() => navigate(docPath(id, workspace))}>{t('openOutline')}</Button>
        <Button size="icon-sm" variant="ghost" aria-label={t('close')} onClick={onClose}><X className="size-4" /></Button>
      </div>
      <div className="min-h-0 flex-1">
        {graph.data ? <OutlineGraph graph={graph.data} pages={NO_PAGES} onPick={() => {}} frame={null} picked={null} />
          : graph.isError ? <Empty icon={<AlertTriangle className="size-5" />} title={t('dbUnreachable')}>{(graph.error as Error).message}</Empty>
          : <Skeleton className="h-full" />}
      </div>
    </aside>
  );
}
