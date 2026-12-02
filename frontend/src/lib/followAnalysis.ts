import api from '@/lib/api';
import { isTemporary } from '@/lib/errors';
import type { AnalysisJob, AnalysisJobProgress } from '@/types';

/**
 * The shortest time between the starts of two checks. The server usually waits
 * longer before it answers. Without this, a quick answer every time would use
 * up the 30 requests a minute that the whole site shares.
 */
export const MIN_GAP_MS = 4_000;

/** When to stop following. The analysis itself carries on. */
export const TIMEOUT_MS = 5 * 60_000;

export type Outcome =
  | { kind: 'complete' | 'failed'; job: AnalysisJob }
  /** It is taking too long to keep following. */
  | { kind: 'timeout' }
  /** Its status cannot be read, and asking again would not help. */
  | { kind: 'error' }
  /** The page asked to stop, such as when someone leaves it. */
  | { kind: 'stopped' };

/** Waits, or stops early when told to. */
function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve) => {
    if (signal.aborted || ms <= 0) return resolve();
    const finish = () => {
      clearTimeout(timer);
      signal.removeEventListener('abort', finish);
      resolve();
    };
    const timer = setTimeout(finish, ms);
    signal.addEventListener('abort', finish);
  });
}

/**
 * Follow an analysis until it finishes.
 *
 * Each check tells the server which status and steps the page has, and the
 * server answers when one changes or after a few seconds. So a change shows
 * soon after it happens, with few requests and no connection left open.
 *
 * A check that fails for now, such as a 502 during a deploy, says nothing
 * about the analysis, so it keeps going. `onTrouble` is told once when checks
 * start failing like that, and once when one works again.
 */
export async function followAnalysis(
  started: AnalysisJob,
  signal: AbortSignal,
  onChange: (job: AnalysisJobProgress) => void,
  onTrouble: (troubled: boolean) => void = () => {}
): Promise<Outcome> {
  const giveUpAt = Date.now() + TIMEOUT_MS;
  let known = started;
  // Not known until the first answer, and never with an older server.
  let seen: string | undefined;
  let first = true;
  let troubled = false;
  const trouble = (now: boolean) => {
    if (now !== troubled) onTrouble((troubled = now));
  };

  while (!signal.aborted) {
    if (known.status === 'complete' || known.status === 'failed') {
      return { kind: known.status, job: known };
    }
    if (Date.now() >= giveUpAt) return { kind: 'timeout' };

    const asked = Date.now();
    try {
      // The first check does not wait, so that a page opened during an
      // analysis shows its steps at once.
      const { data } = await api.get<AnalysisJobProgress>(`/analysis/${known.id}`, {
        params: first ? {} : { wait_while: known.status, seen },
        signal,
      });
      if (signal.aborted) break;
      first = false;
      trouble(false);
      const changed = data.status !== known.status || data.progress !== seen;
      known = data;
      seen = data.progress;
      if (changed) onChange(data);
      // Straight back to the top, so a finished analysis is not held up.
      if (data.status === 'complete' || data.status === 'failed') continue;
    } catch (err) {
      if (signal.aborted) break;
      if (!isTemporary(err)) return { kind: 'error' };
      trouble(true);
    }
    await pause(MIN_GAP_MS - (Date.now() - asked), signal);
  }
  return { kind: 'stopped' };
}
