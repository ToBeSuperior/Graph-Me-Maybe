// The document list's mail laid out as mail reads: a conversation under its first message,
// oldest first, and an attachment under the mail that carried it. Rows that are not mail, and
// mail whose conversation or carrier is not listed (filtered out, or not in the graph), stay
// where they were.
interface MailRow { document_id?: string | null; thread?: string | null; attached_to?: string | null; modified?: number | null;
  versions?: { document_id: string }[] | null }

export function mailTree<T extends MailRow>(rows: T[]): { item: T; depth: number }[] {
  // A message folded into another's row as a version stands for that row.
  const rowOf = new Map<string, string>();
  for (const r of rows) {
    if (!r.document_id) continue;
    rowOf.set(r.document_id, r.document_id);
    for (const v of r.versions ?? []) rowOf.set(v.document_id, r.document_id);
  }
  const mailOf = (r: T) => (r.attached_to ? rowOf.get(r.attached_to) : undefined);
  const threadOf = (r: T) => (r.thread ? rowOf.get(r.thread) ?? r.thread : undefined);
  const attachments = new Map<string, T[]>();
  for (const r of rows) {
    const mail = mailOf(r);
    if (mail && mail !== r.document_id) attachments.set(mail, [...(attachments.get(mail) ?? []), r]);
  }
  const carried = (r: T) => { const mail = mailOf(r); return !!mail && mail !== r.document_id; };
  const threads = new Map<string, T[]>();
  for (const r of rows) {
    const thread = threadOf(r);
    if (thread && !carried(r)) threads.set(thread, [...(threads.get(thread) ?? []), r]);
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
    if (carried(r)) continue; // shown under its mail
    const thread = threadOf(r);
    if (thread) {
      const head = heads.get(thread) as T;
      if (head !== r) continue; // shown under the conversation's first message
      put(head, 0);
      for (const m of [...(threads.get(thread) ?? [])].filter((m) => m !== head).sort((a, b) => when(a) - when(b))) put(m, 1);
      continue;
    }
    put(r, 0);
  }
  return out;
}
