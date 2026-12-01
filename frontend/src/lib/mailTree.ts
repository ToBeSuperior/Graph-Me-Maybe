// The document list's mail laid out as mail reads: a conversation under its first message,
// oldest first, and an attachment under the mail that carried it. Rows that are not mail, and
// mail whose conversation or carrier is not listed (filtered out, or not in the graph), stay
// where they were.
interface MailRow { document_id?: string | null; thread?: string | null; attached_to?: string | null; modified?: number | null }

export function mailTree<T extends MailRow>(rows: T[]): { item: T; depth: number }[] {
  const listed = new Map(rows.filter((r) => r.document_id).map((r) => [r.document_id as string, r]));
  const attachments = new Map<string, T[]>();
  for (const r of rows) {
    if (r.attached_to && listed.has(r.attached_to)) attachments.set(r.attached_to, [...(attachments.get(r.attached_to) ?? []), r]);
  }
  const threads = new Map<string, T[]>();
  for (const r of rows) {
    if (r.thread && !(r.attached_to && listed.has(r.attached_to))) threads.set(r.thread, [...(threads.get(r.thread) ?? []), r]);
  }
  const when = (r: T) => r.modified ?? 0;
  const heads = new Map<string, T>();
  for (const [thread, members] of threads) {
    heads.set(thread, members.find((m) => m.document_id === thread) ?? [...members].sort((a, b) => when(a) - when(b))[0]);
  }

  const out: { item: T; depth: number }[] = [];
  const put = (item: T, depth: number) => {
    out.push({ item, depth });
    for (const carried of attachments.get(item.document_id ?? '') ?? []) put(carried, depth + 1);
  };
  for (const r of rows) {
    if (r.attached_to && listed.has(r.attached_to)) continue; // shown under its mail
    if (r.thread) {
      const head = heads.get(r.thread) as T;
      if (head !== r) continue; // shown under the conversation's first message
      put(head, 0);
      for (const m of [...(threads.get(r.thread) ?? [])].filter((m) => m !== head).sort((a, b) => when(a) - when(b))) put(m, 1);
      continue;
    }
    put(r, 0);
  }
  return out;
}
