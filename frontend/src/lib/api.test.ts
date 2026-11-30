import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import api from './api';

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
