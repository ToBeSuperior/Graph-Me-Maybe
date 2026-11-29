// What a document looks like in the 3D sky: a sphere in its format's colour with a soft halo of
// that colour, and the first characters of its name above it once it or a document tied to it is
// picked (`light`). Every format is the same sphere; only the colour tells them apart.
//
// The sphere, each colour's material and the halo's texture are made once per sky and shared; a
// body is a few meshes pointing at them. A faded body swaps to one shared dim material, so a pick
// touches no material of its own.
import {
  AdditiveBlending, CanvasTexture, Color, Group, Mesh, MeshStandardMaterial, SphereGeometry, Sprite, SpriteMaterial, type Material,
} from 'three';

export type Shape = 'pdf' | 'docx' | 'xlsx' | 'pptx' | 'hwp' | 'eml' | 'other';

export const shapeOf = (format: string): Shape =>
  format === 'hwpx' ? 'hwp' : (['pdf', 'docx', 'xlsx', 'pptx', 'hwp', 'eml'] as const).find((f) => f === format) ?? 'other';

/** How many characters of a name are shown: enough to tell documents apart, short enough that
 * a picked document's neighbours do not cover each other. */
const SHOWN_CHARS = 7;

export const shortName = (name: string) => {
  const chars = [...name.trim()];
  return chars.length > SHOWN_CHARS ? `${chars.slice(0, SHOWN_CHARS).join('').trimEnd()}…` : chars.join('');
};

/** What a pick lights: none until a document is picked, then every document reached from it
 * through ties either way -- the whole part of the map it belongs to, not its neighbours only. */
export const subgraphOf = (picked: string | null, ties: { from: string; to: string }[]) => {
  const reached = new Set<string>();
  if (!picked) return reached;
  const near = new Map<string, string[]>();
  const tie = (a: string, b: string) => { const list = near.get(a); if (list) list.push(b); else near.set(a, [b]); };
  for (const { from, to } of ties) { tie(from, to); tie(to, from); }
  const next = [picked];
  for (let id = next.pop(); id !== undefined; id = next.pop()) {
    if (reached.has(id)) continue;
    reached.add(id);
    next.push(...(near.get(id) ?? []));
  }
  return reached;
};

/** Whose names show and what the camera frames: none until a document is picked, then it and
 * every document tied to it directly -- a whole subgraph can be too large to frame or to name. */
export const neighboursOf = (picked: string | null, ties: { from: string; to: string }[]) =>
  new Set(picked ? [picked, ...ties.flatMap((t) => (t.from === picked ? [t.to] : t.to === picked ? [t.from] : []))] : []);

type At = { x?: number; y?: number; z?: number };
/** The nearest the camera comes to a picked body. */
const CLOSEST = 260;

/** How far from a picked body the camera stands so every body tied to it stays in view: past the
 * farthest of them, with room around it (a 60° view sees about its distance across). */
export const frameDistance = (at: At, tied: At[]) => {
  const reach = Math.max(0, ...tied.map((t) => Math.hypot((t.x ?? 0) - (at.x ?? 0), (t.y ?? 0) - (at.y ?? 0), (t.z ?? 0) - (at.z ?? 0))));
  return Math.max(CLOSEST, reach * 2.6);
};

/** One body's parts a pick fades and lights again; its name is drawn the first time it is shown. */
export type Lit = { core: Mesh; coreMaterial: Material; halo: Sprite; name: string; r: number; object: Group; label?: Sprite };

/** A name's height, as a share of the view's. */
const LABEL_HEIGHT = 0.03;

function haloTexture() {
  const c = document.createElement('canvas');
  c.width = c.height = 64;
  const x = c.getContext('2d')!;
  const g = x.createRadialGradient(32, 32, 0, 32, 32, 32);
  g.addColorStop(0, 'rgba(255,255,255,0.32)');
  g.addColorStop(0.3, 'rgba(255,255,255,0.08)');
  g.addColorStop(1, 'rgba(255,255,255,0)');
  x.fillStyle = g;
  x.fillRect(0, 0, 64, 64);
  return new CanvasTexture(c);
}

function labelSprite(text: string) {
  const c = document.createElement('canvas');
  const x = c.getContext('2d')!;
  const font = '500 28px "Pretendard Variable", system-ui, sans-serif';
  x.font = font;
  const shown = shortName(text);
  c.width = Math.ceil(x.measureText(shown).width) + 16;
  c.height = 40;
  x.font = font;
  x.fillStyle = 'rgba(214,222,240,0.82)';
  x.shadowColor = 'rgba(0,0,0,0.9)';
  x.shadowBlur = 6;
  x.fillText(shown, 8, 29);
  const map = new CanvasTexture(c);
  // The same size on screen however near the camera is, so a name reads from afar and does not
  // fill the view up close.
  const sprite = new Sprite(new SpriteMaterial({ map, transparent: true, depthWrite: false, depthTest: false, sizeAttenuation: false }));
  sprite.renderOrder = 10;
  sprite.scale.set((c.width / c.height) * LABEL_HEIGHT, LABEL_HEIGHT, 1);
  return sprite;
}

/** The shapes and materials of one sky, made once; `dispose` frees them with the sky. */
export function makeBodies(fills: Record<Shape, string>) {
  const sphere = new SphereGeometry(1, 24, 16);
  const halo = haloTexture();
  const dim = new MeshStandardMaterial({ color: '#1E2233', roughness: 0.9 });
  const shapes = Object.keys(fills) as Shape[];
  const surface = Object.fromEntries(shapes.map((s) => {
    const colour = new Color(fills[s]);
    return [s, new MeshStandardMaterial({ color: colour, emissive: colour, emissiveIntensity: 0.25, roughness: 0.4, metalness: 0.1 })];
  })) as Record<Shape, MeshStandardMaterial>;
  const glow = Object.fromEntries(shapes.map((s) => [s, new SpriteMaterial({
    map: halo, color: fills[s], transparent: true, blending: AdditiveBlending, depthWrite: false,
  })])) as Record<Shape, SpriteMaterial>;
  const labels: Sprite[] = [];

  /** A sphere of `shape`'s colour at radius `r`. */
  const body = (shape: Shape, r: number, name: string): { object: Group; lit: Lit } => {
    const object = new Group();
    const core = new Mesh(sphere, surface[shape]);
    core.scale.setScalar(r);
    object.add(core);
    const h = new Sprite(glow[shape]);
    h.scale.setScalar(r * 4.5);
    object.add(h);
    return { object, lit: { core, coreMaterial: surface[shape], halo: h, name, r, object } };
  };

  /** Lit as itself, or faded to the shared dim material with its halo hidden; its name shown
   * only when `named` (and lit). */
  const light = (lit: Lit, on: boolean, named: boolean) => {
    lit.core.material = on ? lit.coreMaterial : dim;
    lit.halo.visible = on;
    if (on && named && !lit.label) {
      lit.label = labelSprite(lit.name);
      lit.label.position.set(0, lit.r * 2 + 8, 0);
      lit.object.add(lit.label);
      labels.push(lit.label);
    }
    if (lit.label) lit.label.visible = on && named;
  };

  const dispose = () => {
    sphere.dispose();
    [...Object.values(surface), ...Object.values(glow), dim].forEach((m) => m.dispose());
    halo.dispose();
    labels.forEach((l) => { l.material.map?.dispose(); l.material.dispose(); });
  };
  return { body, light, dispose };
}
