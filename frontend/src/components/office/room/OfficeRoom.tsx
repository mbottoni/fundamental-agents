'use client';

import Link from 'next/link';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useAnalysis } from '@/hooks/useAnalysis';
import { useApi } from '@/hooks/useApi';
import { useAuth } from '@/hooks/useAuth';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import type { AnalysisJob, AnalysisJobProgress } from '@/types';
import { PEOPLE, type PersonId } from '../art/people';
import PixelText from '../art/PixelText';
import { Button, Field, Kit, Menu, Message, Panel, Window } from '../kit';
import type { PlaceId } from '../scene/layout';
import OfficeScene, { type OfficeSceneProps } from '../scene/OfficeScene';
import { doneCount, PERSON, REPLAY_MS, STEPS, view, WORK, type StepState } from './story';

const STATE_WORDS: Record<StepState, string> = {
  waiting: 'Waiting',
  working: 'Working',
  done: 'Done',
  problem: 'Problem',
  notNeeded: 'Not needed',
};

const FILE_STATES: Record<string, string> = {
  pending: 'waiting',
  gathering_data: 'running',
  analyzing: 'running',
  generating_report: 'running',
  complete: 'done',
  failed: 'failed',
};

const LINKS = [
  { href: '/office', label: 'Office' },
  { href: '/office/desk', label: 'Your desk' },
  { href: '/office/alerts', label: 'Message board' },
  { href: '/office/account', label: 'Account' },
];

type Job = AnalysisJob | AnalysisJobProgress;

/** Running an analysis in the office (#152). The office's state comes only from the server. */
export default function OfficeRoom() {
  const { logout } = useAuth();
  const [ticker, setTicker] = useState('');
  // A new one that has finished, which stays until the next is started.
  const [finished, setFinished] = useState<Job | null>(null);
  const { history, jobsError, limits, canRunAnalysis, active, isAnalyzing, error, troubled, start } =
    useAnalysis({ onFinished: (outcome) => 'job' in outcome && setFinished(outcome.job) });
  const [open, setOpen] = useState<PersonId | 'cabinet' | null>(null);
  // The same as the classic menu's, and as often.
  const { data: alerts } = useApi<{ unread_count: number }>('/alerts/?unread_only=true', {
    every: 120_000,
  });
  const field = useRef<HTMLInputElement>(null);

  const job = active ?? finished;
  // A finished job that the server answered with at once: it was on file.
  const onFile = !!job && job.status === 'complete' && !('steps' in job);

  // How many steps that ended have been shown. A page opened during an
  // analysis starts with what has already happened, without a replay.
  const done = doneCount(job);
  const [shown, setShown] = useState(0);
  const [jobKey, setJobKey] = useState('');
  const key = job ? `${job.id}:${'attempts' in job ? job.attempts : 0}` : '';
  if (key !== jobKey) {
    setJobKey(key);
    // Only one started here is replayed from the start.
    setShown(isAnalyzing || job === finished ? 0 : done);
  }
  useEffect(() => {
    if (shown >= done) return;
    const timer = setTimeout(() => setShown((now) => now + 1), REPLAY_MS);
    return () => clearTimeout(timer);
  }, [shown, done]);

  const now = view(job, shown, onFile);
  // The text always says what is true, even during a replay.
  const truth = view(job, done, onFile).states;

  const places = useMemo(
    () =>
      ({
        front: () => field.current?.focus(),
        records: () => setOpen('records'),
        business: () => setOpen('business'),
        value: () => setOpen('value'),
        numbers: () => setOpen('numbers'),
        writer: () => setOpen('writer'),
        mine: '/office/desk',
        cabinet: () => setOpen('cabinet'),
        board: '/office/alerts',
        account: '/office/account',
      }) satisfies Record<PlaceId, string | (() => void)>,
    []
  );

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setFinished(null);
    start(ticker);
  };
  const stepOf = (person: PersonId) => STEPS.find((step) => PERSON[step] === person);

  return (
    <Kit>
      <header className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4 pt-6">
        <h1>
          <PixelText text="The office" size={4} />
        </h1>
        <div className="flex flex-wrap items-center gap-5">
          <Menu
            label="Menu"
            align="right"
            current="/office"
            links={LINKS}
            last={<InterfaceSwitch to="classic" />}
          />
          <Button onClick={logout}>Log Out</Button>
        </div>
      </header>

      <main className="mx-auto max-w-[1584px] px-4 pb-12 pt-6">
        <div className="mx-auto mb-6 grid max-w-6xl gap-6 md:grid-cols-[minmax(0,1fr)_minmax(0,1fr)] md:items-center">
          <Panel>
            <form onSubmit={submit} noValidate>
              <div className="flex flex-wrap items-end gap-4">
                <Field
                  ref={field}
                  className="min-w-0 flex-1 basis-48"
                  label="Which company?"
                  placeholder="A ticker, such as KO"
                  value={ticker}
                  maxLength={11}
                  autoComplete="off"
                  onChange={(e) => setTicker(e.target.value.toUpperCase().replace(/[^A-Z0-9.-]/g, ''))}
                  disabled={isAnalyzing}
                  error={finished?.status === 'failed' ? undefined : error || undefined}
                  hint={
                    limits.limit !== null
                      ? `Free plan: ${limits.used} of ${limits.limit} analyses used today.`
                      : undefined
                  }
                />
                <Button type="submit" kind="primary" disabled={isAnalyzing || !canRunAnalysis}>
                  {isAnalyzing ? 'Working…' : 'Start'}
                </Button>
              </div>
            </form>
          </Panel>
          <div className="flex min-h-[96px] flex-wrap items-center gap-x-5 gap-y-3">
            <p role="status" className="basis-full text-lg font-semibold">
              {job && !onFile && `${job.ticker}: `}
              {now.sentence}
              {troubled && active && (
                <span className="block text-base font-normal">
                  The connection to the site was lost, so this may be out of date. The analysis
                  carries on, and this page keeps trying.
                </span>
              )}
            </p>
            {now.replaying && (
              <>
                <span className="bg-[#ffe04f] px-2 py-0.5 text-sm font-semibold text-[#22180a]">
                  Replay: this step has already ended
                </span>
                <Button onClick={() => setShown(done)}>Skip the replay</Button>
              </>
            )}
            {now.ready && shown >= done && job?.report_id && (
              <Link href={`/office/report/${job.report_id}`} className="underline underline-offset-4">
                Open the report
              </Link>
            )}
          </div>
        </div>

        <OfficeScene
          poses={now.poses}
          folder={now.folder}
          places={places}
          counts={{ board: { count: alerts?.unread_count ?? 0, meaning: 'unread' } }}
          moveMs={REPLAY_MS / 2}
        />

        <Panel className="mx-auto mt-8 max-w-6xl">
          <h2 className="mb-3 text-lg font-bold">Progress</h2>
          <ol className="grid gap-1">
            {STEPS.map((step) => (
              <li key={step} className="flex justify-between gap-4 border-b-2 border-[#d8bd90] py-2">
                <span>
                  <strong>{PEOPLE[PERSON[step]]}</strong>: {WORK[step]}
                </span>
                <span className="shrink-0 font-bold">{STATE_WORDS[truth[step]]}</span>
              </li>
            ))}
          </ol>
        </Panel>
      </main>

      {open && open !== 'cabinet' && (
        <Window title={PEOPLE[open]} onClose={() => setOpen(null)}>
          {open === 'front' || !stepOf(open) ? (
            <p>Takes your request at the front desk.</p>
          ) : (
            <p>
              {WORK[stepOf(open)!]}. Now: {STATE_WORDS[truth[stepOf(open)!]].toLowerCase()}.
            </p>
          )}
        </Window>
      )}
      {open === 'cabinet' && (
        <Window title="Files" onClose={() => setOpen(null)}>
          {jobsError && <Message kind="bad">{jobsError}</Message>}
          {history.length === 0 && !jobsError && <p>No analyses yet.</p>}
          <ul className="grid gap-3">
            {history.map((one) => (
              <li key={one.id} className="flex flex-wrap justify-between gap-x-4 border-b-2 border-[#d8bd90] pb-2">
                <span>
                  <strong>{one.ticker}</strong>, {FILE_STATES[one.status] ?? one.status},{' '}
                  {new Date(one.created_at).toLocaleDateString()}
                  {one.report_is_older && <em className="block text-sm">An older report</em>}
                </span>
                {one.report_id && one.status === 'complete' && (
                  <Link href={`/office/report/${one.report_id}`} className="underline">
                    Open the report
                  </Link>
                )}
              </li>
            ))}
          </ul>
        </Window>
      )}
    </Kit>
  );
}
