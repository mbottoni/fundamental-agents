import { describe, expect, it } from 'vitest';
import { barDomain } from './chartTheme';

describe('barDomain', () => {
  it.each([
    ['only profits', [1, 2], [0, 'auto']],
    ['profits and losses', [-5, 2], [0, 'auto']],
    ['only losses', [-5, -2], ['auto', 0]],
    ['losses and a missing year', [-5, null, undefined], ['auto', 0]],
    ['a loss and a year of 0', [-5, 0], [0, 'auto']],
    ['nothing', [null], [0, 'auto']],
  ])('includes 0 with %s', (_name, values, expected) => {
    expect(barDomain(values)).toEqual(expected);
  });
});
