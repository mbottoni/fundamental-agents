import { describe, expect, it } from 'vitest';
import { afterSwitch, chosen, interfaceOf, samePageIn } from './ui';

describe('the two interfaces', () => {
  it('uses the office unless classic was chosen', () => {
    expect(chosen(undefined)).toBe('office');
    expect(chosen('')).toBe('office');
    expect(chosen('Classic')).toBe('office');
    expect(chosen('classic')).toBe('classic');
  });

  it('knows which interface a page is part of', () => {
    expect(interfaceOf('/office')).toBe('office');
    expect(interfaceOf('/office/report/7')).toBe('office');
    expect(interfaceOf('/officer')).toBeNull();
    expect(interfaceOf('/dashboard')).toBe('classic');
    expect(interfaceOf('/screener')).toBe('classic');
    expect(interfaceOf('/chart/AAPL')).toBe('classic');
    for (const path of ['/', '/pricing', '/login', '/register', '/account-deleted']) {
      expect(interfaceOf(path)).toBeNull();
    }
  });

  it('opens the same page in the other one', () => {
    const pairs = [
      ['/dashboard', '/office'],
      ['/report/7', '/office/report/7'],
      ['/rating/BRK.B', '/office/rating/BRK.B'],
      ['/alerts', '/office/alerts'],
      ['/account', '/office/account'],
    ];
    for (const [classic, office] of pairs) {
      expect(samePageIn('office', classic)).toBe(office);
      expect(samePageIn('classic', office)).toBe(classic);
    }
    // Your desk has both of classic's private pages.
    expect(samePageIn('office', '/portfolio')).toBe('/office/desk');
    expect(samePageIn('office', '/rating')).toBe('/office/desk');
    expect(samePageIn('classic', '/office/desk')).toBe('/portfolio');
  });

  it('leaves a page alone that is already in it, or part of both', () => {
    expect(samePageIn('office', '/office/report/7')).toBe('/office/report/7');
    expect(samePageIn('classic', '/report/7')).toBe('/report/7');
    expect(samePageIn('office', '/pricing')).toBe('/pricing');
  });

  it('has no office page for what only classic has, and starts there instead', () => {
    expect(samePageIn('office', '/screener')).toBeNull();
    expect(afterSwitch('office', '/screener')).toBe('/office');
    expect(samePageIn('classic', '/office/kit')).toBeNull();
    expect(afterSwitch('classic', '/office/kit')).toBe('/dashboard');
    expect(afterSwitch('classic', '/')).toBe('/');
  });
});
