import { describe, expect, it } from 'vitest';
import { mailTree } from './mailTree';

const row = (id: string, more: { thread?: string | null; attached_to?: string | null; modified?: number } = {}) =>
  ({ document_id: id, thread: null, attached_to: null, modified: 0, ...more });

describe('mailTree', () => {
  it('puts a conversation under its first message, oldest first, and an attachment under its mail', () => {
    const rows = [
      row('plan'),
      row('re2', { thread: 'm1', modified: 30 }),
      row('sheet', { attached_to: 're1' }),
      row('m1', { thread: 'm1', modified: 10 }),
      row('re1', { thread: 'm1', modified: 20 }),
    ];
    expect(mailTree(rows).map(({ item, depth }) => [item.document_id, depth])).toEqual([
      ['plan', 0], ['m1', 0], ['re1', 1], ['sheet', 2], ['re2', 1],
    ]);
  });

  it('puts an attachment under the row its mail is folded into as a version', () => {
    const rows = [
      { ...row('sheet', { attached_to: 'old-copy' }) },
      { ...row('notice'), versions: [{ document_id: 'old-copy' }] },
    ];
    expect(mailTree(rows).map(({ item, depth }) => [item.document_id, depth])).toEqual([['notice', 0], ['sheet', 1]]);
  });

  it('leaves a row whose mail is not listed where it was', () => {
    const rows = [row('sheet', { attached_to: 'gone' }), row('re1', { thread: 'gone', modified: 5 })];
    expect(mailTree(rows).map(({ item, depth }) => [item.document_id, depth])).toEqual([['sheet', 0], ['re1', 0]]);
  });
});
