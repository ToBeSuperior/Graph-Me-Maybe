import { describe, expect, it } from 'vitest';
import { frameDistance, namedOnPick, shortName } from './bodies';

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

  it('names nothing until a document is picked, then it and what it is tied to', () => {
    const ties = [{ from: 'a', to: 'b' }, { from: 'c', to: 'a' }, { from: 'd', to: 'e' }];
    expect(namedOnPick(null, ties)).toEqual(new Set());
    expect(namedOnPick('a', ties)).toEqual(new Set(['a', 'b', 'c']));
  });
});
