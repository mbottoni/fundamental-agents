'use client';

import React, { useCallback, useEffect, useRef, useState, useMemo } from 'react';
import { useRouter } from 'next/navigation';
import Link from 'next/link';
import { useAuth } from '@/hooks/useAuth';
import { useApi } from '@/hooks/useApi';
import api from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';
import { followAnalysis } from '@/lib/followAnalysis';
import type { AnalysisJob, JobStatus } from '@/types';
import AppNav from '@/components/AppNav';
import { ErrorBlock } from '@/components/PageState';
import RequireAuth from '@/components/RequireAuth';

const STATUS_LABELS: Record<JobStatus, string> = {
  pending: 'Pending',
  gathering_data: 'Gathering Data',
  analyzing: 'Analyzing',
  generating_report: 'Generating Report',
  complete: 'Complete',
  failed: 'Failed',
};

const STATUS_COLORS: Record<JobStatus, string> = {
  pending: 'bg-yellow-500/20 text-yellow-400',
  gathering_data: 'bg-blue-500/20 text-blue-400',
  analyzing: 'bg-blue-500/20 text-blue-400',
  generating_report: 'bg-purple-500/20 text-purple-400',
  complete: 'bg-green-500/20 text-green-400',
  failed: 'bg-red-500/20 text-red-400',
};

/** What is happening now. */
const PROGRESS: Record<JobStatus, string> = {
  pending: 'waiting to start',
  gathering_data: 'gathering data',
  analyzing: 'analysing the figures',
  generating_report: 'writing the report',
  complete: 'done',
  failed: 'stopped',
};

const isRunning = (job: AnalysisJob) => job.status !== 'complete' && job.status !== 'failed';

function DashboardPageContent() {
  const { isAuthenticated, isLoading, user, logout } = useAuth();
  const router = useRouter();
  const [ticker, setTicker] = useState('');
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
  // The analysis being followed, if any. One started on this visit opens its
  // report when it is done, and no other can be started until then. One that
  // was already running does neither, or a stuck one would block every visit.
  const [active, setActive] = useState<AnalysisJob | null>(null);
  const [startedHere, setStartedHere] = useState(false);
  const [error, setError] = useState('');
  const following = useRef<AbortController | null>(null);
  // Those already followed on this visit, so that one that timed out is not
  // followed again for ever.
  const followed = useRef(new Set<number>());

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
      const outcome = await followAnalysis(job, stop.signal, setActive);
      // Another analysis is being followed instead, or the page has gone.
      if (outcome.kind === 'stopped') return;

      await Promise.all([reloadJobs(), reloadStats()]);
      if (stop.signal.aborted) return;
      following.current = null;
      setActive(null);
      // The history already shows how an earlier one ended.
      if (!isNew) return;

      if (outcome.kind === 'complete') {
        if (outcome.job.report_id) {
          router.push(`/report/${outcome.job.report_id}`);
        } else {
          setError('Analysis complete, but the report is not available yet.');
        }
      } else if (outcome.kind === 'failed') {
        setError(
          outcome.job.error_message || 'Analysis failed. Please try again with a valid ticker.'
        );
      } else if (outcome.kind === 'timeout') {
        setError(
          'This analysis is taking longer than expected. It will keep running — ' +
            'check the history below in a few minutes.'
        );
      } else {
        setError('An error occurred while checking analysis status.');
      }
    },
    [reloadJobs, reloadStats, router]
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

  const handleAnalysis = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!canRunAnalysis || isAnalyzing) return;

    setError('');

    if (!/^[A-Z0-9]{1,6}([.-][A-Z0-9]{1,4})?$/.test(ticker)) {
      setError('Please enter a valid ticker symbol (e.g. AAPL, BRK.B).');
      return;
    }

    try {
      const response = await api.post<AnalysisJob>('/analysis/', { ticker });
      follow(response.data, true);
    } catch (err) {
      setError(getErrorMessage(err, 'Failed to start analysis. Please try again.'));
    }
  };

  if (isLoading || !isAuthenticated || !user) {
    return (
      <div className="bg-gray-950 text-white min-h-screen flex items-center justify-center">
        <div className="animate-pulse text-gray-400">Loading...</div>
      </div>
    );
  }

  return (
    <div className="bg-gray-950 text-white min-h-screen p-4 md:p-8">
      <div className="-mx-4 md:-mx-8 -mt-4 md:-mt-8 mb-8">
        <AppNav />
      </div>
      <header className="mb-8">
        <h1 className="text-3xl font-bold">Dashboard</h1>
        <p className="text-gray-400">Welcome back, {user.email}</p>
      </header>

      {/* Upgrade Banner */}
      {user.subscription_status !== 'active' && (
        <div className="bg-yellow-500/10 border border-yellow-500/30 text-yellow-300 p-4 rounded-xl mb-8 text-center">
          You are on the free plan ({limits.used}/{limits.limit ?? '—'} analyses used today).{' '}
          <Link href="/pricing" className="font-bold underline ml-1">
            Upgrade to Premium
          </Link>
        </div>
      )}

      {/* New Analysis */}
      <div className="bg-gray-900 border border-gray-800 p-6 rounded-xl mb-8">
        <h2 className="text-xl font-semibold mb-4">New Analysis</h2>
        <form onSubmit={handleAnalysis}>
          <div className="flex gap-4">
            <label htmlFor="analysis-ticker" className="sr-only">
              Ticker to analyse
            </label>
            <input
              id="analysis-ticker"
              type="text"
              value={ticker}
              onChange={(e) => setTicker(e.target.value.toUpperCase().replace(/[^A-Z0-9.-]/g, ''))}
              placeholder="e.g., AAPL or BRK.B"
              maxLength={11}
              className="min-w-0 flex-grow bg-gray-800 border border-gray-700 rounded-xl px-4 py-2.5 focus:outline-none focus:border-blue-500 transition text-white"
              required
              disabled={isAnalyzing}
            />
            <button
              type="submit"
              className="bg-blue-600 hover:bg-blue-700 disabled:bg-gray-700 text-white font-bold py-2 px-6 rounded-xl transition duration-300"
              disabled={isAnalyzing || !canRunAnalysis}
            >
              {isAnalyzing ? 'Analyzing...' : 'Analyze'}
            </button>
          </div>
          {error && (
            <p className="text-red-400 mt-3 text-sm">{error}</p>
          )}
          {/* Always here, so that screen readers announce what is put in it. */}
          <div role="status" className="text-blue-400 text-sm">
            {active && (
              <div className="mt-3 flex items-center gap-2">
                <div
                  aria-hidden="true"
                  className="animate-spin h-4 w-4 border-2 border-blue-400 border-t-transparent rounded-full"
                />
                {active.ticker}: {PROGRESS[active.status] ?? 'in progress'}…
                {isAnalyzing && ' This may take a minute.'}
              </div>
            )}
          </div>
        </form>
      </div>

      {/* Past Jobs */}
      {jobsError && <ErrorBlock message={jobsError} onRetry={reloadJobs} />}
      {history.length > 0 && (
        <div className="bg-gray-900 border border-gray-800 p-6 rounded-xl">
          <h2 className="text-xl font-semibold mb-4">Analysis History</h2>
          <div className="space-y-3">
            {history.map((job) => (
              <div
                key={job.id}
                className="bg-gray-800/50 border border-gray-800 p-4 rounded-xl"
              >
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-4">
                    <span className="font-mono font-bold text-lg">{job.ticker}</span>
                    <span
                      className={`text-xs px-2 py-1 rounded-full font-medium ${
                        STATUS_COLORS[job.status] || 'bg-gray-500/20 text-gray-400'
                      }`}
                    >
                      {STATUS_LABELS[job.status] || job.status}
                    </span>
                  </div>
                  <div className="flex items-center gap-4">
                    <span className="text-gray-400 text-sm">
                      {new Date(job.created_at).toLocaleDateString()}
                    </span>
                    {job.status === 'complete' && job.report_id && (
                      <Link
                        href={`/report/${job.report_id}`}
                        className="text-blue-400 hover:text-blue-300 text-sm font-medium transition"
                      >
                        View Report
                      </Link>
                    )}
                  </div>
                </div>
                {/* Tell the user why it failed rather than leaving a bare badge. */}
                {job.status === 'failed' && job.error_message && (
                  <p className="mt-3 text-sm text-red-300/80 leading-relaxed">
                    {job.error_message}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

export default function DashboardPage() {
  return (
    <RequireAuth>
      <DashboardPageContent />
    </RequireAuth>
  );
}
