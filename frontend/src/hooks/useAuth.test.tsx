import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import RequireAuth from '@/components/RequireAuth';
import api from '@/lib/api';
import { AuthProvider, useAuth } from './useAuth';

// One object, as in Next.js: a new one each time would restart the effects.
const router = vi.hoisted(() => ({ push: vi.fn(), replace: vi.fn() }));
vi.mock('next/navigation', () => ({ useRouter: () => router, usePathname: () => '/rating/AAPL' }));

const USER = { data: { id: 1, email: 'test@example.com', subscription_status: 'free' } };
const fail = (status?: number) => (status ? { response: { status } } : new Error('Network Error'));

let me: Mock;

/** Outside the protected page, which is not shown during a check. */
function SignIn() {
  const { login } = useAuth();
  return <button onClick={() => login('second')}>Sign in</button>;
}

async function open() {
  render(
    <AuthProvider>
      <SignIn />
      <RequireAuth>
        <p>Private page</p>
      </RequireAuth>
    </AuthProvider>
  );
  await act(async () => {});
}

const wait = (ms: number) => act(async () => void (await vi.advanceTimersByTimeAsync(ms)));

beforeEach(() => {
  vi.useFakeTimers();
  router.push.mockReset();
  router.replace.mockReset();
  localStorage.clear();
  localStorage.setItem('token', 'first');
  localStorage.setItem('refresh_token', 'refresh');
  me = vi.spyOn(api, 'get') as unknown as Mock;
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe('a signed-in page', () => {
  it('opens for someone signed in', async () => {
    me.mockResolvedValue(USER);
    await open();
    expect(screen.getByText('Private page')).toBeTruthy();
    expect(router.replace).not.toHaveBeenCalled();
  });

  it('sends someone signed out to the login page, and says where they were going', async () => {
    localStorage.clear();
    await open();
    expect(screen.queryByText('Private page')).toBeNull();
    expect(router.replace).toHaveBeenCalledWith('/login?next=%2Frating%2FAAPL');
    expect(me).not.toHaveBeenCalled();
  });

  it.each([401, 403])('signs out after a %i, without trying again', async (status) => {
    me.mockRejectedValue(fail(status));
    await open();
    expect(localStorage.getItem('token')).toBeNull();
    expect(localStorage.getItem('refresh_token')).toBeNull();
    expect(router.push).toHaveBeenCalledWith('/login');
    expect(me).toHaveBeenCalledTimes(1);
  });

  it('opens when a short outage ends, without going to the login page', async () => {
    me.mockRejectedValueOnce(fail(502)).mockRejectedValueOnce(fail(502)).mockResolvedValue(USER);
    await open();
    await wait(1000);
    expect(screen.queryByText('Private page')).toBeNull();
    await wait(3000);
    expect(screen.getByText('Private page')).toBeTruthy();
    expect(router.replace).not.toHaveBeenCalled();
    expect(router.push).not.toHaveBeenCalled();
  });

  it.each([429, 502, undefined])(
    'keeps the sign-in and offers to try again while the check fails (%s)',
    async (status) => {
      me.mockRejectedValue(fail(status));
      await open();
      await wait(4000);
      expect(me).toHaveBeenCalledTimes(3);
      expect(screen.getByText(/You have not been signed out/)).toBeTruthy();
      expect(localStorage.getItem('token')).toBe('first');
      expect(localStorage.getItem('refresh_token')).toBe('refresh');
      expect(router.replace).not.toHaveBeenCalled();
      expect(router.push).not.toHaveBeenCalled();

      me.mockResolvedValue(USER);
      fireEvent.click(screen.getByText('Try again'));
      await act(async () => {});
      expect(screen.getByText('Private page')).toBeTruthy();
    }
  );

  it('ignores an older check that fails after a newer one started', async () => {
    me.mockResolvedValueOnce(USER);
    await open();

    let refuse!: (error: unknown) => void;
    me.mockReturnValueOnce(new Promise((_resolve, reject) => (refuse = reject)));
    me.mockResolvedValueOnce(USER);
    const signIn = screen.getByText('Sign in');
    fireEvent.click(signIn); // still waiting for an answer
    fireEvent.click(signIn); // the newer check, which succeeds
    await act(async () => {});
    await act(async () => refuse(fail(401)));

    expect(me).toHaveBeenCalledTimes(3);
    expect(localStorage.getItem('token')).toBe('second');
    expect(router.push).not.toHaveBeenCalledWith('/login');
    expect(screen.getByText('Private page')).toBeTruthy();
  });
});
