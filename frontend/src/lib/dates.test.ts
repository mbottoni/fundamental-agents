import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { localToday, monthAndDay, monthAndYear } from './dates';

// CI runs in UTC, where mixing up a day and a time does not show.
const ZONES = ['America/New_York', 'UTC', 'Asia/Tokyo'];

describe.each(ZONES)('in %s', (zone) => {
  const before = process.env.TZ;
  beforeEach(() => {
    process.env.TZ = zone;
  });
  afterEach(() => {
    if (before === undefined) delete process.env.TZ;
    else process.env.TZ = before;
    vi.useRealTimers();
  });

  it('really is in that time zone', () => {
    expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe(zone);
  });

  it.each([
    ['2026-06-01', '6/1'],
    ['2026-01-01', '1/1'],
    ['2026-12-31', '12/31'],
    ['2026-03-01T00:00:00', '3/1'],
  ])('shows %s as the same day', (day, expected) => {
    expect(monthAndDay(day)).toBe(expected);
  });

  it.each([
    ['2026-01-01', 'Jan 2026'],
    ['2026-12-31', 'Dec 2026'],
    ['2026-09-26', 'Sep 2026'],
  ])('shows %s in the same month', (day, expected) => {
    expect(monthAndYear(day)).toBe(expected);
  });
});

describe('localToday', () => {
  it('is the day where the user is, not in UTC', () => {
    const before = process.env.TZ;
    process.env.TZ = 'America/New_York';
    vi.useFakeTimers({ now: new Date('2026-12-01T01:30:00Z') });
    expect(localToday()).toBe('2026-11-30');
    vi.useRealTimers();
    if (before === undefined) delete process.env.TZ;
    else process.env.TZ = before;
  });
});
