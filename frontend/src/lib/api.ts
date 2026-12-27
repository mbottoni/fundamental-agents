import axios, {
  AxiosError,
  AxiosRequestConfig,
  AxiosResponse,
  InternalAxiosRequestConfig,
} from 'axios';
import type { Token } from '@/types';
import { isSignInRefused } from './errors';

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

const TIMEOUT_MS = 30000;

/** `_retry` means: if this is refused, do not refresh and send it again. */
type Retry = { _retry?: boolean };
const NO_REFRESH: AxiosRequestConfig & Retry = { _retry: true };

const api = axios.create({
  baseURL: API_BASE_URL,
  timeout: TIMEOUT_MS,
  headers: {
    'Content-Type': 'application/json',
  },
});

/** Keeps the tokens that every later request, in any tab, will use. */
function storeTokens({ access_token, refresh_token }: Token) {
  localStorage.setItem('token', access_token);
  localStorage.setItem('refresh_token', refresh_token);
}

/**
 * Runs `work` when no other tab, or other work here, is replacing the tokens.
 *
 * Without this, two tabs could send the same refresh token, and the second
 * could be refused and sign both out. Older browsers have no locks, so `work`
 * also has to check what changed while it waited for an answer.
 *
 * Never ask for it again inside `work`: that would wait for ever.
 */
async function inTurn<T>(work: () => Promise<T>): Promise<T> {
  // The lock's answer is the promise `work` returns, which `await` unwraps.
  return navigator.locks ? await navigator.locks.request('tokens', work) : work();
}

/** See `newToken`. Only call this in turn. */
async function newTokenInTurn(refused: string | null): Promise<string | null> {
  const saved = localStorage.getItem('token');
  if (saved && saved !== refused) return saved; // replaced since the request was sent

  const refreshToken = localStorage.getItem('refresh_token');
  if (!refreshToken) {
    _forceLogout();
    return null;
  }

  const wasReplaced = () => localStorage.getItem('refresh_token') !== refreshToken;
  try {
    const { data } = await axios.post<Token>(
      `${API_BASE_URL}/auth/refresh`,
      { refresh_token: refreshToken },
      { timeout: TIMEOUT_MS } // or every tab could wait for ever
    );
    // Someone signed out, or in again, meanwhile. Saving these would undo it.
    if (wasReplaced()) return localStorage.getItem('token');
    storeTokens(data);
    return data.access_token;
  } catch (error) {
    if (!isSignInRefused(error)) throw error;
    if (wasReplaced()) return localStorage.getItem('token');
    _forceLogout();
    throw error;
  }
}

let renewing: Promise<string | null> | null = null;

/**
 * An access token to use instead of the one that was `refused`, or null if
 * nobody is signed in now. Requests refused at the same time share one.
 */
function newToken(refused: string | null): Promise<string | null> {
  renewing ??= inTurn(() => newTokenInTurn(refused)).finally(() => {
    renewing = null;
  });
  return renewing;
}

/**
 * Sends a request that ends this session and answers with new tokens, such as
 * a password change, and keeps them.
 *
 * It holds the turn until they are saved. Otherwise another request could be
 * refused in between, fail to refresh, and sign this browser out.
 */
export async function replaceTokens(path: string, body: unknown): Promise<void> {
  const send = () =>
    inTurn(async () => {
      // Refreshing inside this turn would wait for itself, so it is done below.
      const { data } = await api.post<Token>(path, body, NO_REFRESH);
      storeTokens(data);
    });

  const token = localStorage.getItem('token');
  try {
    await send();
  } catch (error) {
    const refused = (error as AxiosError)?.response?.status === 401;
    if (!refused || !(await newToken(token))) throw error;
    await send();
  }
}

/**
 * Asks the server to end this session, without waiting for an answer: logging
 * out of this browser must not depend on it. `keepalive` lets it be sent even
 * if the tab is closed straight away.
 */
export function endSession(): void {
  const refreshToken = localStorage.getItem('refresh_token');
  if (!refreshToken) return;
  fetch(`${API_BASE_URL}/auth/log-out`, {
    method: 'POST',
    keepalive: true,
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ refresh_token: refreshToken }),
  }).catch(() => {}); // the session then goes on until its tokens run out
}

/**
 * Request interceptor: attach auth token from localStorage.
 */
api.interceptors.request.use(
  (config: InternalAxiosRequestConfig) => {
    if (typeof window !== 'undefined') {
      const token = localStorage.getItem('token');
      if (token && config.headers) {
        config.headers.Authorization = `Bearer ${token}`;
      }
    }
    return config;
  },
  (error) => Promise.reject(error)
);

/**
 * Response interceptor: after a 401, get a new token and send the request once
 * more. If the refresh token is refused too, redirect to login. If refreshing
 * fails for another reason, keep the tokens so that a later request can try
 * again.
 */
api.interceptors.response.use(
  (response: AxiosResponse) => response,
  async (error: AxiosError) => {
    const request = error.config as (InternalAxiosRequestConfig & Retry) | undefined;
    const url = request?.url ?? '';
    if (
      !request ||
      error.response?.status !== 401 ||
      request._retry ||
      // A 401 from these says nothing about the access token.
      url.includes('/auth/login') ||
      url.includes('/auth/refresh')
    ) {
      return Promise.reject(error);
    }

    const sent = String(request.headers.Authorization ?? '').replace(/^Bearer /, '');
    if (!(await newToken(sent || null))) return Promise.reject(error);
    request._retry = true;
    return api(request); // the request interceptor adds the new token
  }
);

/** Forgets the sign-in, in every tab. */
export function clearTokens() {
  localStorage.removeItem('token');
  localStorage.removeItem('refresh_token');
}

function _forceLogout() {
  if (typeof window !== 'undefined') {
    clearTokens();
    if (!window.location.pathname.includes('/login')) {
      window.location.href = '/login';
    }
  }
}

export default api;
