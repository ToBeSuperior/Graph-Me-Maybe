// How a build ended, said once it ends: by the app's shell wherever the reader is, and by a
// conversation whose dropped files it built -- the small window has no shell. One toast a build:
// whichever says it second takes the first's place.
import { toast } from 'sonner';
import type { BuildState } from '../api/client';
import type { useT } from './i18n';

export function sayBuildEnded(build: BuildState, t: ReturnType<typeof useT>) {
  const id = `build-${build.id}`;
  const failed = build.failed.length ? `${t('notProcessed', build.failed.length)} · ${build.failed.join(' · ')}` : undefined;
  const done = [t('buildDone', build.documents, build.embedded),
    build.elapsed != null && t('took', build.elapsed)].filter(Boolean).join(' · ');
  if (build.state === 'error') toast.error(t('buildFailed'), { id, description: build.error ?? '' });
  else if (build.state === 'cancelled') toast.info(t('buildCancelled', build.documents, build.skipped ?? 0), { id, description: failed });
  else if (!build.documents && build.failed.length) toast.error(t('buildNothingRead'), { id, description: failed });
  else if (!build.documents && build.known) toast.info(t('buildAllKnown', build.known), { id });
  else if (build.failed.length) toast.warning(done, { id, description: failed });
  else toast.success(done, { id, description: build.known ? t('alreadyIn', build.known) : undefined });
}

/** Whether a build left something unread that the reader should be told of. */
export const leftUnread = (build: BuildState) => build.state === 'error' || build.failed.length > 0;
