import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import api, { replaceTokens } from './api';

type Sent = { url: string; token: string };

let sent: Sent[];
/** The status for each request to the API. The default accepts only the new token. */
let statusFor: (request: Sent) => number;

const tokens = () => [localStorage.getItem('token'), localStorage.getItem('refresh_token')];

function failure(status: number) {
  const response = { status, data: {}, statusText: '', headers: {}, config: {} as never };
  return new AxiosError('failed', undefined, undefined, undefined, response);
}

/** A refresh that waits until the test answers it. */
function heldRefresh() {
  let succeed!: () => void;
  let fail!: (error: unknown) => void;
  const post = vi.spyOn(axios, 'post').mockReturnValue(
    new Promise((resolve, reject) => {
      succeed = () => resolve({ data: { access_token: 'new', refresh_token: 'new-refresh' } });
      fail = reject;
    })
  );
  return { post, succeed, fail };
}

beforeEach(() => {
  sent = [];
  statusFor = ({ token }) => (token === 'Bearer new' ? 200 : 401);
  localStorage.clear();
  localStorage.setItem('token', 'old');
  localStorage.setItem('refresh_token', 'old-refresh');
  vi.stubGlobal('location', { pathname: '/dashboard', href: '' });

  api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
    const request = { url: config.url ?? '', token: String(config.headers.Authorization) };
    sent.push(request);
    const status = statusFor(request);
    const response = { status, data: request.url, statusText: '', headers: {}, config };
    if (status >= 400) throw new AxiosError('failed', undefined, config, undefined, response);
    return response;
  };
});

describe('refreshing the token', () => {
  it('happens once for several refused requests, and each is sent again', async () => {
    const refresh = heldRefresh();
    const requests = Promise.all(['/a', '/b', '/c'].map((url) => api.get(url)));
    await vi.waitFor(() => expect(sent).toHaveLength(3));
    await vi.waitFor(() => expect(refresh.post).toHaveBeenCalled());
    refresh.succeed();

    expect((await requests).map((r) => r.data).sort()).toEqual(['/a', '/b', '/c']);
    expect(refresh.post).toHaveBeenCalledTimes(1);
    expect(refresh.post.mock.calls[0][1]).toEqual({ refresh_token: 'old-refresh' });
    expect(sent.slice(3).map((r) => r.token)).toEqual(Array(3).fill('Bearer new'));
    expect(tokens()).toEqual(['new', 'new-refresh']);
  });

  it('fails every waiting request and signs out when it is refused', async () => {
    const refresh = heldRefresh();
    const requests = Promise.allSettled(['/a', '/b'].map((url) => api.get(url)));
    await vi.waitFor(() => expect(sent).toHaveLength(2));
    await vi.waitFor(() => expect(refresh.post).toHaveBeenCalled());
    refresh.fail(failure(401));

    expect((await requests).map((r) => r.status)).toEqual(['rejected', 'rejected']);
    expect(tokens()).toEqual([null, null]);
    expect(window.location.href).toBe('/login');
  });

  it.each([
    ['a 502', failure(502)],
    ['a 429', failure(429)],
    ['no connection', new AxiosError('Network Error')],
  ])('keeps the user signed in after %s, and a later request can refresh', async (_name, error) => {
    const post = vi.spyOn(axios, 'post').mockRejectedValueOnce(error);
    await expect(api.get('/a')).rejects.toBe(error);
    expect(tokens()).toEqual(['old', 'old-refresh']);
    expect(window.location.href).toBe('');

    post.mockResolvedValueOnce({ data: { access_token: 'new', refresh_token: 'new-refresh' } });
    expect((await api.get('/b')).data).toBe('/b');
  });

  it('is tried once for a request that is refused again', async () => {
    statusFor = () => 401;
    const post = vi
      .spyOn(axios, 'post')
      .mockResolvedValue({ data: { access_token: 'new', refresh_token: 'new-refresh' } });
    await expect(api.get('/a')).rejects.toMatchObject({ response: { status: 401 } });
    expect(post).toHaveBeenCalledTimes(1);
    expect(sent).toHaveLength(2);
  });

  it('is not tried without a refresh token', async () => {
    localStorage.removeItem('refresh_token');
    const post = vi.spyOn(axios, 'post');
    await expect(api.get('/a')).rejects.toBeTruthy();
    expect(post).not.toHaveBeenCalled();
    expect(tokens()).toEqual([null, null]);
  });

  it('is not tried for a wrong password', async () => {
    const post = vi.spyOn(axios, 'post');
    await expect(api.post('/auth/login', {})).rejects.toMatchObject({ response: { status: 401 } });
    expect(post).not.toHaveBeenCalled();
    expect(tokens()).toEqual(['old', 'old-refresh']);
  });

  it.each([403, 404, 429, 500])('is not tried after a %i', async (status) => {
    statusFor = () => status;
    const post = vi.spyOn(axios, 'post');
    await expect(api.get('/a')).rejects.toMatchObject({ response: { status } });
    expect(post).not.toHaveBeenCalled();
    expect(tokens()).toEqual(['old', 'old-refresh']);
  });
});

describe('tokens that change while a refresh waits for its answer', () => {
  it('does not sign someone back in after they sign out', async () => {
    const refresh = heldRefresh();
    const request = api.get('/a');
    await vi.waitFor(() => expect(refresh.post).toHaveBeenCalled());
    localStorage.clear();
    refresh.succeed();

    await expect(request).rejects.toMatchObject({ response: { status: 401 } });
    expect(tokens()).toEqual([null, null]);
  });

  it.each(['succeeds', 'is refused'])('keeps newer tokens when it %s', async (outcome) => {
    statusFor = ({ token }) => (token === 'Bearer newer' ? 200 : 401);
    const refresh = heldRefresh();
    const request = api.get('/a');
    await vi.waitFor(() => expect(refresh.post).toHaveBeenCalled());
    localStorage.setItem('token', 'newer');
    localStorage.setItem('refresh_token', 'newer-refresh');
    if (outcome === 'succeeds') refresh.succeed();
    else refresh.fail(failure(401));

    expect((await request).data).toBe('/a');
    expect(tokens()).toEqual(['newer', 'newer-refresh']);
    expect(window.location.href).toBe('');
  });

  it('gives up in the end, because other tabs are waiting', async () => {
    const post = vi
      .spyOn(axios, 'post')
      .mockResolvedValue({ data: { access_token: 'new', refresh_token: 'new-refresh' } });
    await api.get('/a');
    expect(post.mock.calls[0][2]?.timeout).toBeGreaterThan(0);
  });
});

describe('taking turns with other tabs', () => {
  /** The browser's locks: one at a time, and asking again inside one waits for ever. */
  let last: Promise<unknown>;
  const request = <T,>(_name: string, work: () => Promise<T>): Promise<T> => {
    const result = last.then(work);
    last = result.catch(() => {});
    return result;
  };
  /** Another tab, which holds the turn until it is told to stop. */
  function otherTab() {
    let finish!: () => void;
    request('tokens', () => new Promise<void>((resolve) => (finish = resolve)));
    return () => finish();
  }

  beforeEach(() => {
    last = Promise.resolve();
    vi.stubGlobal('navigator', { locks: { request } });
  });

  it('uses the tokens another tab saved, without refreshing', async () => {
    const post = vi.spyOn(axios, 'post');
    const finish = otherTab();
    const response = api.get('/a');
    await vi.waitFor(() => expect(sent).toHaveLength(1));
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(sent).toHaveLength(1);

    localStorage.setItem('token', 'new');
    localStorage.setItem('refresh_token', 'new-refresh');
    finish();
    expect((await response).data).toBe('/a');
    expect(sent.map((r) => r.token)).toEqual(['Bearer old', 'Bearer new']);
    expect(post).not.toHaveBeenCalled();
  });

  it('signs out here too when another tab was signed out', async () => {
    const post = vi.spyOn(axios, 'post');
    const finish = otherTab();
    const response = api.get('/a');
    await vi.waitFor(() => expect(sent).toHaveLength(1));
    localStorage.clear();
    finish();

    await expect(response).rejects.toMatchObject({ response: { status: 401 } });
    expect(post).not.toHaveBeenCalled();
    expect(window.location.href).toBe('/login');
  });

  describe('replaceTokens', () => {
    const accept = (valid: () => string) => {
      const adapter = api.defaults.adapter as (c: InternalAxiosRequestConfig) => Promise<object>;
      statusFor = ({ token }) => (token === `Bearer ${valid()}` ? 200 : 401);
      api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
        const response = await adapter(config);
        const data = { access_token: 'changed', refresh_token: 'changed-refresh' };
        return (config.url === '/change' ? { ...response, data } : response) as never;
      };
    };

    it('lets a request refused in between use the new tokens', async () => {
      let valid = 'old';
      let answer!: () => void;
      accept(() => valid);
      const adapter = api.defaults.adapter as (c: InternalAxiosRequestConfig) => Promise<never>;
      api.defaults.adapter = async (config: InternalAxiosRequestConfig) => {
        const response = await adapter(config);
        if (config.url === '/change') {
          valid = 'changed'; // the server has changed it, but the answer is late
          await new Promise<void>((resolve) => (answer = resolve));
        }
        return response;
      };
      const post = vi.spyOn(axios, 'post').mockRejectedValue(failure(401));

      const change = replaceTokens('/change', {});
      await vi.waitFor(() => expect(answer).toBeTruthy());
      const other = api.get('/a');
      await vi.waitFor(() => expect(sent).toHaveLength(2));
      await new Promise((resolve) => setTimeout(resolve, 20));
      answer();

      await change;
      expect((await other).data).toBe('/a');
      expect(post).not.toHaveBeenCalled();
      expect(tokens()).toEqual(['changed', 'changed-refresh']);
    });

    it('refreshes first if the access token has expired, without waiting for itself', async () => {
      accept(() => 'new');
      const post = vi
        .spyOn(axios, 'post')
        .mockResolvedValue({ data: { access_token: 'new', refresh_token: 'new-refresh' } });
      await replaceTokens('/change', {});
      expect(post).toHaveBeenCalledTimes(1);
      expect(sent.map((r) => r.token)).toEqual(['Bearer old', 'Bearer new']);
      expect(tokens()).toEqual(['changed', 'changed-refresh']);
    });

    it('signs out if the session has ended', async () => {
      statusFor = () => 401;
      vi.spyOn(axios, 'post').mockRejectedValue(failure(401));
      await expect(replaceTokens('/change', {})).rejects.toBeTruthy();
      expect(sent).toHaveLength(1);
      expect(tokens()).toEqual([null, null]);
    });

    it('changes nothing after an error, and lets the next one take its turn', async () => {
      statusFor = ({ url }) => (url === '/change' ? 400 : 200);
      const post = vi.spyOn(axios, 'post');
      await expect(replaceTokens('/change', {})).rejects.toMatchObject({
        response: { status: 400 },
      });
      expect(sent).toHaveLength(1);
      expect(post).not.toHaveBeenCalled();
      expect(tokens()).toEqual(['old', 'old-refresh']);
      await request('tokens', async () => {});
    });
  });
});
