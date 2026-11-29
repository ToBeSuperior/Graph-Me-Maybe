import { describe, expect, it } from 'vitest';
import { frameDistance, neighboursOf, shortName, subgraphOf } from './bodies';

describe('framing a picked document', () => {
  it('stands back far enough to keep every tied document in view', () => {
    const at = { x: 0, y: 0, z: 0 };
    const near = frameDistance(at, [{ x: 30, y: 0, z: 0 }]);
    const far = frameDistance(at, [{ x: 30, y: 0, z: 0 }, { x: 0, y: 400, z: 0 }]);
    expect(far).toBeGreaterThan(near);
    expect(far).toBeGreaterThan(400);
  });

  it('keeps a lone document at a readable distance', () => {
    expect(frameDistance({ x: 5, y: 5, z: 5 }, [])).toBeGreaterThanOrEqual(200);
  });
});

describe('names in the 3D map', () => {
  it('shows only the first seven characters of a name', () => {
    expect(shortName('Quarterly Sample Report')).toBe('Quarter…');
    expect(shortName('예시 문서 작성 안내서')).toBe('예시 문서 작…');
    expect(shortName('Memo')).toBe('Memo');
  });

  it('lights nothing until a document is picked, then every document reached from it', () => {
    const ties = [{ from: 'a', to: 'b' }, { from: 'c', to: 'a' }, { from: 'b', to: 'f' }, { from: 'g', to: 'f' }, { from: 'd', to: 'e' }];
    expect(subgraphOf(null, ties)).toEqual(new Set());
    expect(subgraphOf('a', ties)).toEqual(new Set(['a', 'b', 'c', 'f', 'g']));
    expect(subgraphOf('e', ties)).toEqual(new Set(['d', 'e']));
    expect(subgraphOf('h', ties)).toEqual(new Set(['h']));
  });

  it('names and frames only the picked document and those tied to it directly', () => {
    const ties = [{ from: 'a', to: 'b' }, { from: 'c', to: 'a' }, { from: 'b', to: 'f' }, { from: 'd', to: 'e' }];
    expect(neighboursOf(null, ties)).toEqual(new Set());
    expect(neighboursOf('a', ties)).toEqual(new Set(['a', 'b', 'c']));
    expect(neighboursOf('h', ties)).toEqual(new Set(['h']));
  });
});
