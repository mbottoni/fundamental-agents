import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/hooks/useAuth';
import api from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';
import { followAnalysis, type Outcome } from '@/lib/followAnalysis';
import type { AnalysisJob, AnalysisJobProgress } from '@/types';

export const isRunning = (job: AnalysisJob) =>
  job.status !== 'complete' && job.status !== 'failed';

const TICKER = /^[A-Z0-9]{1,6}([.-][A-Z0-9]{1,4})?$/;

/**
 * Starting and following analyses, for the dashboard and the office alike, so
 * that both behave the same (#152).
 *
 * One started on this visit is told to `onFinished` when it is done, and no
 * other can be started until then. One that was already running, such as after
 * a reload, is followed too, but does neither: a stuck one would otherwise
 * block every visit.
 */
export function useAnalysis({
  onFinished,
}: {
  /** A new one has finished, well or not. Not called when the page has gone. */
  onFinished: (outcome: Exclude<Outcome, { kind: 'stopped' }>) => void;
}) {
  const { user } = useAuth();
  const {
    data: jobs,
    error: jobsError,
    reload: reloadJobs,
  } = useApi<AnalysisJob[]>('/analysis/', {
    failure: 'Your analysis history could not be loaded.',
  });
  // The daily limit is a server setting. Repeated here, the two could differ.
  // Without this, the server still decides.
  const { data: stats, reload: reloadStats } = useApi<{
    free_tier_daily_limit: number | null;
    analyses_today: number;
  }>('/dashboard/stats');
  // The analysis being followed, if any, with its steps once they are known.
  const [active, setActive] = useState<AnalysisJob | AnalysisJobProgress | null>(null);
  const [startedHere, setStartedHere] = useState(false);
  const [error, setError] = useState('');
  // Checks are failing for now, such as during a deploy.
  const [troubled, setTroubled] = useState(false);
  const following = useRef<AbortController | null>(null);
  // Those already followed on this visit, so that one that timed out is not
  // followed again for ever.
  const followed = useRef(new Set<number>());
  // The latest one, without following again when the page gives a new one.
  const finished = useRef(onFinished);
  finished.current = onFinished;

  const limits = {
    used: stats?.analyses_today ?? 0,
    limit: stats?.free_tier_daily_limit ?? null,
  };
  // The one being followed is newer than the loaded history. It is only added
  // here: changing the loaded history while it loads would cancel that, and
  // lose the rest of it.
  const history = active
    ? [active, ...(jobs ?? []).filter((job) => job.id !== active.id)].sort((a, b) => b.id - a.id)
    : jobs ?? [];

  const canRunAnalysis = useMemo(() => {
    if (!user) return false;
    if (user.subscription_status === 'active') return true;
    if (limits.limit === null) return true; // unknown limit: let the server decide
    return limits.used < limits.limit;
  }, [user, limits.used, limits.limit]);

  const isAnalyzing = active !== null && startedHere;

  const follow = useCallback(
    async (job: AnalysisJob, isNew: boolean) => {
      following.current?.abort();
      const stop = new AbortController();
      following.current = stop;
      followed.current.add(job.id);
      setStartedHere(isNew);
      setActive(job);
      const outcome = await followAnalysis(job, stop.signal, setActive, setTroubled);
      if (!stop.signal.aborted) setTroubled(false);
      // Another analysis is being followed instead, or the page has gone.
      if (outcome.kind === 'stopped') return;

      await Promise.all([reloadJobs(), reloadStats()]);
      if (stop.signal.aborted) return;
      following.current = null;
      setActive(null);
      // The history already shows how an earlier one ended.
      if (!isNew) return;

      if (outcome.kind === 'complete' && !outcome.job.report_id) {
        setError('Analysis complete, but the report is not available yet.');
      } else if (outcome.kind === 'failed') {
        setError(
          outcome.job.error_message || 'Analysis failed. Please try again with a valid ticker.'
        );
      } else if (outcome.kind === 'timeout') {
        setError(
          'This analysis is taking longer than expected. It will keep running — ' +
            'check the history below in a few minutes.'
        );
      } else if (outcome.kind === 'error') {
        setError('An error occurred while checking analysis status.');
      }
      finished.current(outcome);
    },
    [reloadJobs, reloadStats]
  );

  // Pick up an analysis that is still running, such as after a reload.
  useEffect(() => {
    const running = jobs?.find((job) => isRunning(job) && !followed.current.has(job.id));
    if (running && !following.current) follow(running, false);
  }, [jobs, follow]);

  useEffect(() => {
    const seen = followed.current;
    return () => {
      following.current?.abort();
      following.current = null;
      seen.clear();
    };
  }, []);

  /** Starts one for this ticker, already in capitals. */
  const start = useCallback(
    async (ticker: string) => {
      if (!canRunAnalysis || isAnalyzing) return;
      setError('');
      if (!TICKER.test(ticker)) {
        setError('Please enter a valid ticker symbol (e.g. AAPL, BRK.B).');
        return;
      }
      try {
        const response = await api.post<AnalysisJob>('/analysis/', { ticker });
        follow(response.data, true);
      } catch (err) {
        setError(getErrorMessage(err, 'Failed to start analysis. Please try again.'));
      }
    },
    [canRunAnalysis, isAnalyzing, follow]
  );

  return {
    history,
    jobsError,
    reloadJobs,
    limits,
    canRunAnalysis,
    active,
    isAnalyzing,
    error,
    troubled,
    start,
  };
}
