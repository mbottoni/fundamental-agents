import { describe, expect, it } from 'vitest';
import { getErrorMessage, isSignInRefused, isTemporary } from './errors';

const answer = (status: number, data: unknown = {}) => ({ response: { status, data } });

describe('getErrorMessage', () => {
  it('shows a plain message from the API', () => {
    expect(getErrorMessage(answer(400, { detail: 'Not a ticker.' }))).toBe('Not a ticker.');
  });

  it('joins validation messages', () => {
    const detail = [
      { loc: ['body', 'price'], msg: 'Too small.', type: 'x' },
      { loc: ['body', 'priced_on'], msg: 'Not a date.', type: 'y' },
    ];
    expect(getErrorMessage(answer(422, { detail }))).toBe('Too small. Not a date.');
  });

  it.each([
    ['no response', new Error('Network Error')],
    ['an HTML error page', answer(502, '<html>Bad Gateway</html>')],
    ['an empty list', answer(422, { detail: [] })],
    ['an unexpected shape', answer(400, { detail: { a: 1 } })],
    ['nothing', undefined],
  ])('uses the fallback for %s', (_name, err) => {
    expect(getErrorMessage(err, 'Fallback.')).toBe('Fallback.');
  });
});

describe('isTemporary', () => {
  it.each([429, 500, 502, 503])('is true for %i', (status) => {
    expect(isTemporary(answer(status))).toBe(true);
  });

  it('is true without a response', () => {
    expect(isTemporary(new Error('Network Error'))).toBe(true);
  });

  it.each([400, 401, 403, 404, 422])('is false for %i', (status) => {
    expect(isTemporary(answer(status))).toBe(false);
  });
});

describe('isSignInRefused', () => {
  it.each([401, 403])('is true for %i', (status) => {
    expect(isSignInRefused(answer(status))).toBe(true);
  });

  it.each([400, 404, 429, 500, 502, 503])('is false for %i', (status) => {
    expect(isSignInRefused(answer(status))).toBe(false);
  });

  it('is false without a response', () => {
    expect(isSignInRefused(new Error('Network Error'))).toBe(false);
    expect(isSignInRefused(undefined)).toBe(false);
  });
});
