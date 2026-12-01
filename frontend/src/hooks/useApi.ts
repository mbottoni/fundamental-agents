import { useCallback } from 'react';
import useSWR, { useSWRConfig, type Key, type SWRConfiguration } from 'swr';
import { useAuth } from '@/hooks/useAuth';
import api from '@/lib/api';
import { getErrorMessage, isOutage } from '@/lib/errors';

// Loaded data is kept in memory and outlives a sign-out, which does not reload
// the page. So every key starts with the user it belongs to. Otherwise, the
// next person to sign in on the same tab could see the last one's portfolio.
type ApiKey = readonly [userId: number, path: string];

const RETRY_AFTER_MS = 5_000;
const MAX_RETRIES = 2;

const CONFIG: SWRConfiguration = {
  // Coming back to the tab reloads what is on it, but at most once a minute:
  // the whole site shares a limit of 30 requests a minute.
  focusThrottleInterval: 60_000,
  // Only what a deploy looks like. A 429 says to slow down, and a 503 is this
  // API saying that it cannot answer for now: asking again makes both worse.
  onErrorRetry: (error, _key, _config, revalidate, { retryCount }) => {
    if (!isOutage(error) || retryCount > MAX_RETRIES) return;
    setTimeout(() => revalidate({ retryCount }), RETRY_AFTER_MS);
  },
};

interface Options {
  /** What to say when it cannot be loaded and the API gives no reason. */
  failure?: string;
  /** Load it again this often, in milliseconds, while the tab is visible. */
  every?: number;
  /** It never changes, so it is only loaded once. */
  fixed?: boolean;
}

/**
 * Data from the API, for the signed-in user.
 *
 * Components that ask for the same path share one request. If loading it again
 * fails, what was already loaded stays and `error` stays empty: a brief outage
 * must not replace a page that someone is reading.
 */
export function useApi<T>(path: string, { failure, every, fixed }: Options = {}) {
  const { user } = useAuth();
  const key: ApiKey | null = user ? [user.id, path] : null;

  const { data, error, isValidating, mutate } = useSWR<T, unknown, ApiKey | null>(
    key,
    async ([, requested]: ApiKey) => (await api.get<T>(requested)).data,
    {
      ...CONFIG,
      refreshInterval: every ?? 0,
      ...(fixed && {
        revalidateIfStale: false,
        revalidateOnFocus: false,
        revalidateOnReconnect: false,
      }),
    }
  );

  const reload = useCallback(() => mutate(), [mutate]);
  /** Show this now, such as the answer to a change, without loading it again. */
  const setData = useCallback(
    (next: T | ((current?: T) => T | undefined)) => mutate(next as T, { revalidate: false }),
    [mutate]
  );

  const hasFailed = data === undefined && error !== undefined && !isValidating;
  return {
    data,
    error: hasFailed ? getErrorMessage(error, failure) : '',
    loading: data === undefined && !hasFailed,
    reload,
    setData,
  };
}

/** Loads again everything on the page whose path starts with this. */
export function useReloadPaths() {
  const { user } = useAuth();
  const { mutate } = useSWRConfig();
  const userId = user?.id;

  return useCallback(
    (prefix: string) =>
      mutate(
        (key: Key) => Array.isArray(key) && key[0] === userId && String(key[1]).startsWith(prefix)
      ),
    [mutate, userId]
  );
}
