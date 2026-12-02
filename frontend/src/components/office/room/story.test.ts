import { describe, expect, it } from 'vitest';
import type { AnalysisJobProgress, AnalysisStep } from '@/types';
import { PERSON_IDS } from '../art/people';
import { doneCount, PERSON, STEPS, view } from './story';

const job = (
  status: AnalysisJobProgress['status'],
  steps: [AnalysisStep['name'], AnalysisStep['state']][] = [],
  // As the server counts: 0 until a worker first takes it.
  attempts = status === 'pending' ? 0 : 1
): AnalysisJobProgress => ({
  id: 5, ticker: 'KO', status, user_id: 1, created_at: '2026-12-01T12:00:00Z', progress: '',
  attempts, error_message: status === 'failed' ? 'It failed.' : null,
  steps: steps.map(([name, state]) => ({ name, state, started_at: '2026-12-01T12:00:00Z' })),
});

const working = (v: ReturnType<typeof view>) => PERSON_IDS.filter((id) => v.poses[id] === 'working');
const DONE = STEPS.map((step) => [step, 'done'] as [AnalysisStep['name'], 'done']);

describe('view', () => {
  it('has someone working only while their own step really runs, or is a labelled replay', () => {
    const all = [
      job('pending'), job('pending', [], 1), job('gathering_data'),
      job('gathering_data', [['filings', 'working']]),
      job('analyzing', [['filings', 'done'], ['business', 'working']]),
      job('failed', [['filings', 'done'], ['business', 'failed']]),
      job('failed'), job('complete', DONE),
    ];
    for (const one of all) {
      for (let shown = 0; shown <= doneCount(one); shown += 1) {
        const v = view(one, shown, false);
        const who = working(v);
        expect(who.length).toBeLessThanOrEqual(1);
        if (!who.length) continue;
        const step = STEPS.find((name) => PERSON[name] === who[0])!;
        const real = one.steps.find((s) => s.name === step);
        // A replay is of a step that ended. Otherwise the step is running now.
        expect(real?.state).toBe(v.replaying ? 'done' : 'working');
        expect(v.states[step]).toBe('working');
      }
    }
  });

  it('replays the steps in order, then says what is true', () => {
    const done = job('complete', DONE);
    const seen = STEPS.map((_, shown) => working(view(done, shown, false))[0]);
    expect(seen).toEqual(STEPS.map((step) => PERSON[step]));
    const end = view(done, STEPS.length, false);
    expect([end.replaying, end.ready, end.sentence]).toEqual([false, true, 'Your report is ready.']);
    expect(Object.values(end.states)).toEqual(STEPS.map(() => 'done'));
  });

  it('never shows more than has ended', () => {
    const now = job('analyzing', [['filings', 'done'], ['business', 'working']]);
    expect(view(now, 9, false)).toEqual(view(now, 1, false));
    expect(view(now, 1, false).replaying).toBe(false);
  });

  it('shows a problem at the desk where it happened, with the reason', () => {
    const v = view(job('failed', [['filings', 'done'], ['business', 'failed']]), 1, false);
    expect(v.poses.business).toBe('problem');
    expect(v.states).toMatchObject({ filings: 'done', business: 'problem', value: 'waiting' });
    expect(v.sentence).toBe('It failed.');
    expect(view(job('failed'), 0, false).poses.front).toBe('problem');
  });

  it('has nobody work on a report that was on file', () => {
    const v = view({ ...job('complete'), steps: undefined } as never, 0, true);
    expect(working(v)).toEqual([]);
    expect(Object.values(v.states)).toEqual(STEPS.map(() => 'notNeeded'));
    expect(v.sentence).toContain('We already had a report on KO');
  });

  it('tells waiting for the first time from waiting to try again', () => {
    expect(view(job('pending'), 0, false).sentence).toBe('Waiting for a free worker.');
    expect(view(job('pending', [], 1), 0, false).sentence).toContain('tried again');
    expect(view(null, 0, false).folder).toBeNull();
  });

  it('keeps the names of things in their capitals', () => {
    const v = view(job('gathering_data', [['filings', 'working']]), 0, false);
    expect(v.sentence).toBe('Records clerk: Getting the filings from the SEC.');
  });
});
