// The documents of the graph as a sky: each document a body whose shape and colour say its format
// (`bodies.ts`), sized by how much it is tied, no name shown until one is picked; a cited link an arc carrying
// light toward what it cites, a similar pair a faint thread. It turns slowly until held. Picking a
// body makes it the point the camera turns about and frames it with what it is tied to; the wheel
// draws near to the pointer.
//
// Kept light for a personal computer: the layout runs a fixed number of steps and stops, nothing
// is drawn while no one touches it (unless it is turning), and nothing is drawn while the page is
// hidden. The pixel ratio is capped at 2. Shapes and materials are shared by every body. A name
// shows only on a picked body and those tied to it, cut to its first characters (any body shows
// its whole name on hover).
import ForceGraph3D, { type ForceGraph3DInstance } from '3d-force-graph';
import { useEffect, useRef } from 'react';
import { AdditiveBlending, BufferAttribute, BufferGeometry, Points, PointsMaterial, Vector2 } from 'three';
import { UnrealBloomPass } from 'three/examples/jsm/postprocessing/UnrealBloomPass.js';
import type { CorpusMap } from '../api/client';
import { formatOf } from '../lib/format';
import { frameDistance, makeBodies, neighboursOf, subgraphOf, shapeOf, type Lit, type Shape } from './bodies';

type Body = { id: string; name: string; shape: Shape; size: number; x?: number; y?: number; z?: number };
type Tie = { source: string | Body; target: string | Body; cites: boolean; weight: number };

// The bloom's chain turns the clear colour to sRGB once more, so the sky is given near black to
// come out as the page's #00000d around it.
const SKY = '#000001';
const IDLE_MS = 2500;
const STARS = 1200;
const DIM = '#1E2233';

export default function Space3D({ map, palette, names, picked, onPick, turning, onTouch }: {
  map: CorpusMap;
  /** Each format's colour, as its icon has everywhere else. */
  palette: Record<Shape, string>;
  /** The label each document shows on hover. */
  names: Map<string, string>;
  picked: string | null;
  onPick: (id: string | null) => void;
  /** Turning slowly on its own (the page stops it while a body is picked). */
  turning: boolean;
  /** The reader took hold of it (a press on the sky): the page stops its turning. */
  onTouch: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const graph = useRef<ForceGraph3DInstance | null>(null);
  const pick = useRef(onPick);
  pick.current = onPick;
  const touch = useRef(onTouch);
  touch.current = onTouch;
  const turningNow = useRef(turning);
  turningNow.current = turning;
  const pickedNow = useRef(picked);
  pickedNow.current = picked;
  const wake = useRef<() => void>(() => {});
  const fit = useRef<(ms: number) => void>(() => {});
  const lights = useRef<{ lit: Map<string, Lit>; light: (l: Lit, on: boolean, named: boolean) => void } | null>(null);

  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const degree = new Map<string, number>();
    [...map.links, ...map.similar].forEach((l) => {
      degree.set(l.from, (degree.get(l.from) ?? 0) + 1);
      degree.set(l.to, (degree.get(l.to) ?? 0) + 1);
    });
    const nodes: Body[] = map.documents.map((d) => ({
      id: d.id, name: names.get(d.id) ?? d.label, shape: shapeOf(formatOf(d.label)),
      size: 1 + Math.sqrt(degree.get(d.id) ?? 0) + Math.min(d.mentions ?? 0, 8) * 0.2,
    }));
    const bodies = makeBodies(palette);
    const lit = new Map<string, Lit>();
    const objects = new Map(nodes.map((n) => {
      const made = bodies.body(n.shape, 7 * Math.cbrt(n.size), n.name);
      lit.set(n.id, made.lit);
      bodies.light(made.lit, true, false);
      return [n.id, made.object];
    }));
    lights.current = { lit, light: bodies.light };
    const links: Tie[] = [
      ...map.links.map((l) => ({ source: l.from, target: l.to, cites: true, weight: l.count })),
      ...map.similar.map((l) => ({ source: l.from, target: l.to, cites: false, weight: l.score })),
    ];
    const many = nodes.length > 400;
    // Framed on the documents tied to others: a lone one drifts far out and would leave the rest
    // a speck in the middle.
    const tied = (n: object) => degree.has((n as Body).id) || !degree.size;
    fit.current = (ms: number) => g.zoomToFit(ms, 30, tied);

    const g = new ForceGraph3D(el, { controlType: 'orbit', rendererConfig: { antialias: !many, powerPreference: 'high-performance' } })
      .backgroundColor(SKY)
      .showNavInfo(false)
      .width(el.clientWidth).height(el.clientHeight)
      .nodeId('id')
      .nodeThreeObject((n) => objects.get((n as Body).id)!)
      .nodeLabel((n) => (n as Body).name)
      .linkColor((l) => ((l as Tie).cites ? '#9FB8FF' : '#5B6478'))
      .linkOpacity(0.35)
      .linkWidth((l) => ((l as Tie).cites ? 0.6 + Math.min((l as Tie).weight, 4) * 0.3 : 0))
      .linkCurvature((l) => ((l as Tie).cites ? 0.18 : 0))
      .linkDirectionalParticles((l) => ((l as Tie).cites && !many ? 2 : 0))
      .linkDirectionalParticleWidth(1.6)
      .linkDirectionalParticleSpeed(0.006)
      .linkDirectionalParticleColor(() => '#DDE6FF')
      .warmupTicks(many ? 60 : 100)
      .cooldownTicks(many ? 80 : 120)
      .enableNodeDrag(false)
      .onNodeClick((n) => pick.current((n as Body).id))
      .onBackgroundClick(() => pick.current(null))
      .graphData({ nodes, links });
    g.renderer().setPixelRatio(Math.min(window.devicePixelRatio, 2));

    const bloom = new UnrealBloomPass(new Vector2(el.clientWidth, el.clientHeight), 0.75, 0.4, 0.55);
    g.postProcessingComposer().addPass(bloom);

    // A few points far off, so the sky has depth when it turns.
    const where = new Float32Array(STARS * 3);
    for (let i = 0; i < STARS; i++) {
      const r = 1800 + Math.random() * 1600, t = Math.random() * Math.PI * 2, p = Math.acos(2 * Math.random() - 1);
      where.set([r * Math.sin(p) * Math.cos(t), r * Math.sin(p) * Math.sin(t), r * Math.cos(p)], i * 3);
    }
    const sky = new BufferGeometry();
    sky.setAttribute('position', new BufferAttribute(where, 3));
    const stars = new Points(sky, new PointsMaterial({ color: '#8C96B8', size: 2, sizeAttenuation: false, transparent: true, opacity: 0.7, blending: AdditiveBlending, depthWrite: false }));
    g.scene().add(stars);

    const controls = g.controls() as { autoRotate: boolean; autoRotateSpeed: number; zoomToCursor: boolean; enableDamping: boolean; dampingFactor: number; screenSpacePanning: boolean; addEventListener: (e: string, f: () => void) => void };
    controls.autoRotate = turningNow.current;
    controls.autoRotateSpeed = 0.6;
    // The wheel draws near to what the pointer is on, not to the middle of the view, and the
    // point turned about follows it there; a picked body becomes that point (below).
    controls.zoomToCursor = true;
    controls.enableDamping = true;
    controls.dampingFactor = 0.08;
    controls.screenSpacePanning = true;

    // Drawing stops once the layout has settled and no one has touched it for a moment; any
    // touch draws again. A turning sky keeps drawing.
    let settled = false, idle = 0 as unknown as ReturnType<typeof setTimeout>, paused = false;
    const sleep = () => {
      clearTimeout(idle);
      idle = setTimeout(() => {
        if (settled && !turningNow.current && !document.hidden) { g.pauseAnimation(); paused = true; }
      }, IDLE_MS);
    };
    const awake = () => {
      if (paused && !document.hidden) { g.resumeAnimation(); paused = false; }
      controls.autoRotate = turningNow.current;
      sleep();
    };
    wake.current = awake;
    g.onEngineStop(() => { settled = true; if (!pickedNow.current) fit.current(600); sleep(); });
    // The first frame is framed too, so the sky does not open far off while the layout settles.
    const framed = setTimeout(() => { if (!pickedNow.current) fit.current(400); }, 300);
    const hidden = () => {
      if (document.hidden) { g.pauseAnimation(); paused = true; } else awake();
    };
    const events = ['pointerdown', 'pointermove', 'wheel'] as const;
    events.forEach((e) => el.addEventListener(e, awake, { passive: true }));
    const held = () => touch.current();
    el.addEventListener('pointerdown', held, { passive: true });
    document.addEventListener('visibilitychange', hidden);
    const resize = new ResizeObserver(() => {
      g.width(el.clientWidth).height(el.clientHeight);
      bloom.setSize(el.clientWidth, el.clientHeight);
      awake();
    });
    resize.observe(el);
    graph.current = g;
    return () => {
      clearTimeout(idle);
      clearTimeout(framed);
      resize.disconnect();
      events.forEach((e) => el.removeEventListener(e, awake));
      el.removeEventListener('pointerdown', held);
      document.removeEventListener('visibilitychange', hidden);
      sky.dispose();
      (stars.material as PointsMaterial).dispose();
      g._destructor();
      bodies.dispose();
      graph.current = null;
      lights.current = null;
    };
  }, [map, palette, names]);

  // A turning sky stops turning when asked; a still one starts again.
  useEffect(() => { wake.current(); }, [turning]);

  // A picked body: the camera flies toward it.
  useEffect(() => {
    const g = graph.current;
    if (!g) return;
    wake.current();
    // The picked body and every body reached from it keep their light, and so do the ties among
    // them; the rest fade. Only it and the bodies tied to it directly show their names.
    const ties = [...map.links, ...map.similar];
    const near = subgraphOf(picked, ties);
    const named = neighboursOf(picked, ties);
    const lit = (id: string) => !picked || near.has(id);
    const end = (e: string | Body) => (typeof e === 'string' ? e : e.id);
    const bodies = lights.current;
    bodies?.lit.forEach((l, id) => bodies.light(l, lit(id), named.has(id)));
    g.linkColor((l) => (lit(end((l as Tie).source))
        ? ((l as Tie).cites ? '#9FB8FF' : '#5B6478') : DIM));
    // Letting go of a pick leaves the camera where it is: the reader was looking there.
    if (!picked) return;
    const all = g.graphData().nodes as Body[];
    const node = all.find((n) => n.id === picked);
    if (!node || node.x === undefined) return;
    // The picked body becomes the point the sky turns about, and the camera comes to it along
    // the line it is seen on now, to where every body tied to it directly is in view.
    const { x = 0, y = 0, z = 0 } = node;
    const eye = g.cameraPosition();
    const off = Math.hypot(eye.x - x, eye.y - y, eye.z - z) || 1;
    const stop = frameDistance(node, all.filter((n) => n.id !== picked && named.has(n.id)));
    g.cameraPosition({ x: x + ((eye.x - x) / off) * stop, y: y + ((eye.y - y) / off) * stop, z: z + ((eye.z - z) / off) * stop }, { x, y, z }, 1200);
  }, [picked, map]);

  return <div ref={box} className="absolute inset-0" />;
}
