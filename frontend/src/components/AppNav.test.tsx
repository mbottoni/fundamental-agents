import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import AppNav from './AppNav';

const path = vi.hoisted(() => ({ now: '/rating/AAPL' }));
vi.mock('next/navigation', () => ({ usePathname: () => path.now }));
vi.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ isAuthenticated: false, user: null, logout: () => {} }),
}));

async function current(pathname: string) {
  path.now = pathname;
  render(<AppNav />);
  await act(async () => {});
  return screen
    .getAllByRole('link')
    .filter((link) => link.getAttribute('aria-current') === 'page')
    .map((link) => link.textContent);
}

afterEach(cleanup);

describe('AppNav', () => {
  it('has each link once', async () => {
    await current('/');
    const targets = screen.getAllByRole('link').map((link) => link.getAttribute('href'));
    expect(targets).toContain('/portfolio');
    expect(new Set(targets).size).toBe(targets.length);
  });

  it.each([
    ['/portfolio', ['Portfolio']],
    ['/rating/AAPL', ['Ratings']],
    ['/ratings-elsewhere', []],
    ['/alerts', []],
  ])('marks the current page at %s', async (pathname, expected) => {
    expect(await current(pathname)).toEqual(expected);
  });
});
