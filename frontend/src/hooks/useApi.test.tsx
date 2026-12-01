import React from 'react';
import { act, cleanup, render, screen } from '@testing-library/react';
import { SWRConfig, type Cache } from 'swr';
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import api from '@/lib/api';
import { useApi, useReloadPaths } from './useApi';

const auth = vi.hoisted(() => ({ user: null as { id: number } | null }));
vi.mock('@/hooks/useAuth', () => ({ useAuth: () => auth }));

type Result = ReturnType<typeof useApi<string>>;

let get: Mock;
let shown: Result;
/** Every value shown, including any shown for only a moment. */
let everShown: (string | undefined)[];
let reloadPaths: (prefix: string) => Promise<unknown>;

function Page({ path = '/portfolio/', every, fixed }: {
  path?: string;
  every?: number;
  fixed?: boolean;
}) {
  shown = useApi<string>(path, { failure: 'It could not be loaded.', every, fixed });
  reloadPaths = useReloadPaths();
  everShown.push(shown.data);
  return <p>{shown.data ?? (shown.error || 'Loading')}</p>;
}

const fail = (status?: number) => (status ? { response: { status } } : new Error('Network'));
const wait = (ms = 0) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

// The same memory for the whole test, as on the site, but not between tests.
let memory: Cache;
const inSite = (page: React.ReactNode) => (
  <SWRConfig value={{ provider: () => memory }}>{page}</SWRConfig>
);

beforeEach(() => {
  vi.useFakeTimers();
  memory = new Map();
  auth.user = { id: 1 };
  everShown = [];
  get = vi.spyOn(api, 'get') as unknown as Mock;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('whose data it is', () => {
  it('never shows one user what was loaded for another on the same tab', async () => {
    get.mockResolvedValueOnce({ data: 'first user, private' });
    const { rerender } = render(inSite(<Page />));
    await wait();
    expect(shown.data).toBe('first user, private');

    everShown = [];
    auth.user = null; // signed out, without the page reloading
    rerender(inSite(<Page />));
    await wait();
    let answer!: (value: unknown) => void;
    get.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
    auth.user = { id: 2 };
    rerender(inSite(<Page />));
    await wait();
    expect(shown.loading).toBe(true);
    await act(async () => answer({ data: 'second user' }));
    expect(shown.data).toBe('second user');
    expect(everShown).not.toContain('first user, private');
  });

  it('does not show a late answer to the next user', async () => {
    let late!: (value: unknown) => void;
    get.mockReturnValueOnce(new Promise((resolve) => (late = resolve)));
    const { rerender } = render(inSite(<Page />));
    await wait();

    get.mockResolvedValueOnce({ data: 'second user' });
    auth.user = { id: 2 };
    rerender(inSite(<Page />));
    await wait();
    await act(async () => late({ data: 'first user, private' }));
    await wait(5_000);
    expect(shown.data).toBe('second user');
    expect(everShown).not.toContain('first user, private');
  });

  it('asks for nothing while nobody is signed in', async () => {
    auth.user = null;
    render(inSite(<Page />));
    await wait(10_000);
    expect(get).not.toHaveBeenCalled();
    expect(shown.loading).toBe(true);
  });
});

describe('loading', () => {
  it('sends one request for components that ask for the same thing', async () => {
    get.mockResolvedValue({ data: 'shared' });
    render(inSite(<><Page /><Page /></>));
    await wait();
    expect(screen.getAllByText('shared')).toHaveLength(2);
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('loads again on request, and shows what is already there meanwhile', async () => {
    get.mockResolvedValueOnce({ data: 'old' }).mockResolvedValueOnce({ data: 'new' });
    render(inSite(<Page />));
    await wait();
    await act(async () => void (await shown.reload()));
    expect(shown.data).toBe('new');
    expect(everShown.slice(everShown.indexOf('old'))).not.toContain(undefined);
  });

  it('shows the answer to a change without loading it again', async () => {
    get.mockResolvedValue({ data: 'old' });
    render(inSite(<Page />));
    await wait();
    await act(async () => void (await shown.setData('changed')));
    expect(shown.data).toBe('changed');
    await act(async () => void (await shown.setData((current) => `${current} twice`)));
    expect(shown.data).toBe('changed twice');
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('is not undone by an older answer that arrives after a change', async () => {
    get.mockResolvedValueOnce({ data: 'old' });
    render(inSite(<Page />));
    await wait();
    let late!: (value: unknown) => void;
    get.mockReturnValueOnce(new Promise((resolve) => (late = resolve)));
    act(() => void shown.reload());
    await act(async () => void (await shown.setData('changed')));
    await act(async () => late({ data: 'old' }));
    expect(shown.data).toBe('changed');
  });

  it('can load every path that starts the same way, and no others', async () => {
    get.mockResolvedValue({ data: 'x' });
    render(inSite(
      <>
        <Page path="/alerts/" />
        <Page path="/alerts/?unread_only=true" />
        <Page path="/portfolio/" />
      </>
    ));
    await wait(3_000);
    get.mockClear();
    await act(async () => void (await reloadPaths('/alerts/')));
    expect(get.mock.calls.map((call) => call[0]).sort()).toEqual([
      '/alerts/', '/alerts/?unread_only=true',
    ]);
  });
});

describe('loading again by itself', () => {
  const comeBack = async () => {
    act(() => void window.dispatchEvent(new Event('focus')));
    await wait(10); // SWR acts on it a moment later
  };

  it('happens on coming back to the tab, at most once a minute', async () => {
    get.mockResolvedValue({ data: 'x' });
    render(inSite(<Page />));
    await wait(50_000);
    await comeBack();
    expect(get).toHaveBeenCalledTimes(1); // loaded less than a minute ago
    for (const total of [2, 3]) {
      await wait(61_000);
      for (let i = 0; i < 5; i += 1) await comeBack();
      expect(get).toHaveBeenCalledTimes(total);
    }
  });

  it('never happens for something fixed', async () => {
    get.mockResolvedValue({ data: 'x' });
    render(inSite(<Page fixed />));
    await wait(120_000);
    await comeBack();
    expect(get).toHaveBeenCalledTimes(1);
  });

  it('happens on a timer when asked', async () => {
    get.mockResolvedValue({ data: 'x' });
    render(inSite(<Page every={120_000} />));
    await wait(119_000);
    expect(get).toHaveBeenCalledTimes(1);
    await wait(2_000);
    expect(get).toHaveBeenCalledTimes(2);
  });
});

describe('failures', () => {
  it.each([502, 504, undefined])('tries again during an outage (%s)', async (status) => {
    get.mockRejectedValueOnce(fail(status)).mockResolvedValueOnce({ data: 'back' });
    render(inSite(<Page />));
    await wait();
    expect(shown.error).toBe('It could not be loaded.');
    await wait(5_000);
    expect(shown.data).toBe('back');
    expect(shown.error).toBe('');
  });

  it('gives up after a few tries, and can be asked to try again', async () => {
    get.mockRejectedValue(fail(502));
    render(inSite(<Page />));
    await wait(120_000);
    expect(get).toHaveBeenCalledTimes(3);
    get.mockResolvedValue({ data: 'back' });
    await act(async () => void (await shown.reload()));
    expect(shown.data).toBe('back');
  });

  it.each([400, 403, 404, 429, 500, 503])('does not try again after a %i', async (status) => {
    get.mockRejectedValue(fail(status));
    render(inSite(<Page />));
    await wait(120_000);
    expect(get).toHaveBeenCalledTimes(1);
    expect(shown).toMatchObject({ error: 'It could not be loaded.', loading: false });
  });

  it('keeps showing what was loaded when loading it again fails', async () => {
    get.mockResolvedValueOnce({ data: 'loaded' }).mockRejectedValue(fail(500));
    render(inSite(<Page />));
    await wait();
    await act(async () => void (await shown.reload().catch(() => {})));
    expect(shown).toMatchObject({ data: 'loaded', error: '', loading: false });
  });
});
