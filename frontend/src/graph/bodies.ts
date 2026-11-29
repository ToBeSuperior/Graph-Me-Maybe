// What a document looks like in the 3D sky: a body whose shape says its format, a soft halo of
// its colour, and its name floating above it when the sky asks for it (`light`).
//
//   PDF   a planet with a ring        (a fixed, printed thing)
//   DOCX  a smooth sphere             (running text)
//   XLSX  a glass cube with its edges (a grid)
//   PPTX  an octahedron, a cut gem    (slides, facets)
//   HWP   a dodecahedron
//   EML   a small tetrahedron         (a message, a shard)
//
// Every shape, material and the halo's texture are made once per sky and shared; a body is a
// few meshes pointing at them. A faded body swaps to one shared dim material, so a pick touches
// no material of its own.
import {
  AdditiveBlending, BoxGeometry, CanvasTexture, Color, DodecahedronGeometry, DoubleSide, EdgesGeometry, Group,
  IcosahedronGeometry, LineBasicMaterial, LineSegments, Mesh, MeshStandardMaterial, OctahedronGeometry,
  RingGeometry, SphereGeometry, Sprite, SpriteMaterial, TetrahedronGeometry, type BufferGeometry, type Material,
} from 'three';

export type Shape = 'pdf' | 'docx' | 'xlsx' | 'pptx' | 'hwp' | 'eml' | 'other';

export const shapeOf = (format: string): Shape =>
  format === 'hwpx' ? 'hwp' : (['pdf', 'docx', 'xlsx', 'pptx', 'hwp', 'eml'] as const).find((f) => f === format) ?? 'other';

/** One body's parts a pick fades and lights again; its name is drawn the first time it is shown. */
export type Lit = { core: Mesh; coreMaterial: Material; halo: Sprite; extra: (Mesh | LineSegments)[]; name: string; r: number; object: Group; label?: Sprite };

/** A turn per this many milliseconds: the facets catch the light as the sky moves. */
const SPIN_MS = 24_000;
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
  const shown = text.length > 28 ? `${text.slice(0, 27)}…` : text;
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
  const geometry: Record<Shape, BufferGeometry> = {
    pdf: new IcosahedronGeometry(1, 3),
    docx: new SphereGeometry(1, 24, 16),
    xlsx: new BoxGeometry(1.45, 1.45, 1.45),
    pptx: new OctahedronGeometry(1.3),
    hwp: new DodecahedronGeometry(1.15),
    eml: new TetrahedronGeometry(1.35),
    other: new IcosahedronGeometry(1.1, 0),
  };
  const ring = new RingGeometry(1.55, 2.05, 64);
  const edges = new EdgesGeometry(geometry.xlsx);
  const halo = haloTexture();
  const dim = new MeshStandardMaterial({ color: '#1E2233', roughness: 0.9 });
  const shapes = Object.keys(geometry) as Shape[];
  const surface = Object.fromEntries(shapes.map((s) => {
    const colour = new Color(fills[s]);
    return [s, new MeshStandardMaterial({
      color: colour, emissive: colour, emissiveIntensity: s === 'xlsx' ? 0.12 : 0.2,
      roughness: s === 'docx' ? 0.35 : 0.5, metalness: s === 'pptx' || s === 'hwp' ? 0.35 : 0.1,
      flatShading: s !== 'docx' && s !== 'pdf',
      transparent: s === 'xlsx', opacity: s === 'xlsx' ? 0.45 : 1,
    })];
  })) as Record<Shape, MeshStandardMaterial>;
  const glow = Object.fromEntries(shapes.map((s) => [s, new SpriteMaterial({
    map: halo, color: fills[s], transparent: true, blending: AdditiveBlending, depthWrite: false,
  })])) as Record<Shape, SpriteMaterial>;
  const ringMaterial = new MeshStandardMaterial({ color: fills.pdf, emissive: fills.pdf, emissiveIntensity: 0.15,
    transparent: true, opacity: 0.55, side: DoubleSide });
  const edgeMaterial = new LineBasicMaterial({ color: fills.xlsx, transparent: true, opacity: 0.9 });
  const labels: Sprite[] = [];

  /** A body of `shape` at radius `r`. */
  const body = (shape: Shape, r: number, name: string): { object: Group; lit: Lit } => {
    const object = new Group();
    const core = new Mesh(geometry[shape], surface[shape]);
    core.scale.setScalar(r);
    // A slow turn of its own, only while the sky is drawn: no cost when it rests.
    const tilt = Math.random() * Math.PI;
    core.rotation.set(tilt, tilt / 2, 0);
    if (shape !== 'docx') core.onBeforeRender = () => { core.rotation.y = tilt + (performance.now() / SPIN_MS) * Math.PI * 2; };
    object.add(core);
    const extra: (Mesh | LineSegments)[] = [];
    if (shape === 'pdf') {
      const band = new Mesh(ring, ringMaterial);
      band.scale.setScalar(r);
      band.rotation.set(Math.PI / 2.6, tilt / 3, 0);
      object.add(band);
      extra.push(band);
    }
    if (shape === 'xlsx') {
      const lines = new LineSegments(edges, edgeMaterial);
      core.add(lines);
      extra.push(lines);
    }
    const h = new Sprite(glow[shape]);
    h.scale.setScalar(r * 4.5);
    object.add(h);
    return { object, lit: { core, coreMaterial: surface[shape], halo: h, extra, name, r, object } };
  };

  /** Lit as itself, or faded to the shared dim material with its halo hidden; its name shown
   * only when `named` (and lit). */
  const light = (lit: Lit, on: boolean, named: boolean) => {
    lit.core.material = on ? lit.coreMaterial : dim;
    lit.halo.visible = on;
    lit.extra.forEach((e) => { e.visible = on; });
    if (on && named && !lit.label) {
      lit.label = labelSprite(lit.name);
      lit.label.position.set(0, lit.r * 2 + 8, 0);
      lit.object.add(lit.label);
      labels.push(lit.label);
    }
    if (lit.label) lit.label.visible = on && named;
  };

  const dispose = () => {
    [...Object.values(geometry), ring, edges].forEach((g) => g.dispose());
    [...Object.values(surface), ...Object.values(glow), ringMaterial, edgeMaterial, dim].forEach((m) => m.dispose());
    halo.dispose();
    labels.forEach((l) => { l.material.map?.dispose(); l.material.dispose(); });
  };
  return { body, light, dispose };
}
