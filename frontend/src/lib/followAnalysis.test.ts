import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import api from '@/lib/api';
import type { AnalysisJob, JobStatus } from '@/types';
import { followAnalysis, MIN_GAP_MS, TIMEOUT_MS, type Outcome } from './followAnalysis';

const job = (status: JobStatus): AnalysisJob => ({
  id: 5, ticker: 'AAPL', status, user_id: 1, created_at: '2026-06-01T12:00:00Z',
});
const answer = (status: JobStatus) => ({ data: job(status) });
const failure = (status?: number) => (status ? { response: { status } } : new Error('Network'));

let get: Mock;
let stop: AbortController;
let changes: JobStatus[];
let outcome: Outcome | undefined;

function follow(status: JobStatus = 'pending') {
  followAnalysis(job(status), stop.signal, (found) => changes.push(found.status)).then(
    (result) => (outcome = result)
  );
}
const wait = (ms: number) => vi.advanceTimersByTimeAsync(ms);
/** The status each check said it already had. */
const told = () => get.mock.calls.map((call) => call[1].params.wait_while);

beforeEach(() => {
  vi.useFakeTimers();
  stop = new AbortController();
  changes = [];
  outcome = undefined;
  get = vi.spyOn(api, 'get') as unknown as Mock;
});
afterEach(() => {
  stop.abort();
  vi.useRealTimers();
});

describe('followAnalysis', () => {
  it('asks straight away, says what it knows, and reports each change once', async () => {
    get
      .mockResolvedValueOnce(answer('pending'))
      .mockResolvedValueOnce(answer('analyzing'))
      .mockResolvedValueOnce(answer('analyzing'))
      .mockResolvedValueOnce(answer('complete'));
    follow();
    await wait(0);
    expect(get.mock.calls[0][0]).toBe('/analysis/5');
    await wait(MIN_GAP_MS * 3);
    // The first does not wait, so that a page opened meanwhile is up to date.
    expect(told()).toEqual([undefined, 'pending', 'analyzing', 'analyzing']);
    expect(changes).toEqual(['analyzing', 'complete']);
    expect(outcome).toEqual({ kind: 'complete', job: job('complete') });
  });

  it('reports each change of step, and says which it has seen', async () => {
    const at = (progress: string) => ({ data: { ...job('analyzing'), steps: [], progress } });
    get
      .mockResolvedValueOnce(at('1.1'))
      .mockResolvedValueOnce(at('1.3'))
      .mockResolvedValueOnce(at('1.3'))
      .mockRejectedValueOnce(failure(502))
      .mockResolvedValue(answer('complete'));
    follow('analyzing');
    await wait(MIN_GAP_MS * 4);
    const seen = get.mock.calls.map((call) => call[1].params.seen);
    expect(seen).toEqual([undefined, '1.1', '1.3', '1.3', '1.3']);
    expect(told()).toEqual([undefined, 'analyzing', 'analyzing', 'analyzing', 'analyzing']);
    expect(changes).toEqual(['analyzing', 'analyzing', 'complete']);
  });

  it('asks no faster when a step changes every time', async () => {
    let n = 0;
    get.mockImplementation(async () => ({
      data: { ...job('analyzing'), steps: [], progress: `1.${(n += 1)}` },
    }));
    follow('analyzing');
    await wait(60_000 - 1);
    expect(get).toHaveBeenCalledTimes(15);
  });

  it.each(['complete', 'failed'] as const)('says %s as soon as it is told', async (status) => {
    get.mockResolvedValue(answer(status));
    follow();
    await wait(0);
    expect(outcome).toEqual({ kind: status, job: job(status) });
  });

  it('asks nothing about an analysis that has already finished', async () => {
    follow('failed');
    await wait(0);
    expect(outcome).toEqual({ kind: 'failed', job: job('failed') });
    expect(get).not.toHaveBeenCalled();
  });

  it('says once when checks start failing for now, and once when they work again', async () => {
    const trouble: boolean[] = [];
    get
      .mockResolvedValueOnce(answer('pending'))
      .mockRejectedValueOnce(failure(502))
      .mockRejectedValueOnce(failure())
      .mockRejectedValueOnce(failure(504))
      .mockResolvedValueOnce(answer('analyzing'))
      .mockRejectedValueOnce(failure(401));
    followAnalysis(job('pending'), stop.signal, () => {}, (now) => trouble.push(now)).then(
      (result) => (outcome = result)
    );
    await wait(MIN_GAP_MS * 6);
    expect(trouble).toEqual([true, false]);
    // A refusal is not trouble for now: it ends the following.
    expect(outcome).toEqual({ kind: 'error' });
  });

  it('waits again after a first check that failed', async () => {
    get.mockRejectedValueOnce(failure(502)).mockResolvedValue(answer('pending'));
    follow();
    await wait(MIN_GAP_MS * 2);
    expect(told()).toEqual([undefined, undefined, 'pending']);
  });

  it('leaves most of the request limit for the rest of the site', async () => {
    get.mockResolvedValue(answer('pending')); // always at once, as older servers do
    follow();
    await wait(60_000 - 1);
    expect(get).toHaveBeenCalledTimes(15);
  });

  it('asks again at once when the server has already waited', async () => {
    const serverWait = MIN_GAP_MS * 2;
    get.mockImplementation(
      () => new Promise((resolve) => setTimeout(() => resolve(answer('pending')), serverWait))
    );
    follow();
    await wait(serverWait);
    expect(get).toHaveBeenCalledTimes(2);
  });

  it.each([502, 429, undefined])('carries on after a check that fails for now (%s)', async (status) => {
    get.mockRejectedValueOnce(failure(status)).mockResolvedValueOnce(answer('complete'));
    follow();
    await wait(MIN_GAP_MS - 1);
    expect(get).toHaveBeenCalledTimes(1); // not again at once
    await wait(1);
    expect(outcome?.kind).toBe('complete');
  });

  it.each([401, 403, 404])('stops after a %i, which asking again would not change', async (status) => {
    get.mockRejectedValue(failure(status));
    follow();
    await wait(MIN_GAP_MS * 3);
    expect(outcome).toEqual({ kind: 'error' });
    expect(get).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['nothing changes', () => get.mockResolvedValue(answer('pending'))],
    ['every check fails', () => get.mockRejectedValue(failure(502))],
  ])('gives up in the end when %s', async (_name, set) => {
    set();
    follow();
    await wait(TIMEOUT_MS - 1);
    expect(outcome).toBeUndefined();
    await wait(MIN_GAP_MS);
    expect(outcome).toEqual({ kind: 'timeout' });
  });

  it('stops between checks', async () => {
    get.mockResolvedValue(answer('pending'));
    follow();
    await wait(1);
    stop.abort();
    await wait(0);
    expect(outcome).toEqual({ kind: 'stopped' });
    await wait(MIN_GAP_MS * 3);
    expect(get).toHaveBeenCalledTimes(1);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('stops during a check, and ignores its answer', async () => {
    let finish!: (value: unknown) => void;
    get.mockReturnValue(new Promise((resolve) => (finish = resolve)));
    follow();
    await wait(0);
    expect(get.mock.calls[0][1].signal).toBe(stop.signal); // so the request is cancelled
    stop.abort();
    finish(answer('complete'));
    await wait(0);
    expect(outcome).toEqual({ kind: 'stopped' });
    expect(changes).toEqual([]);
  });
});
