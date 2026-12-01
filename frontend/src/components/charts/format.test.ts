import { describe, expect, it } from 'vitest';
import { fmtAmount } from './format';

describe('fmtAmount', () => {
  it.each([
    [1.25e9, 'USD', 'USD 1.25B'],
    [-2e8, 'JPY', '-JPY 200M'],
    [12.96e12, 'JPY', 'JPY 12.96T'],
    // A reported 0 is a figure. A missing one is not.
    [0, 'EUR', 'EUR 0'],
    [null, 'USD', 'Not available'],
    [undefined, 'USD', 'Not available'],
    // Without a currency it must not become dollars.
    [5e6, null, '5M'],
  ])('shows %s in %s as %s', (value, currency, expected) => {
    expect(fmtAmount(value, currency)).toBe(expected);
  });
});
