import { describe, expect, it } from 'vitest';
import { fmtMargin, marginsOf } from './margins';

const year = (year_end: string, revenue: number | null, operating: number | null) => ({
  year_end, revenue, operating_income: operating, net_income: 50, free_cash_flow: null,
});

describe('margins', () => {
  it('is each figure as a share of the same year’s revenue', () => {
    expect(marginsOf([year('2025-12-31', 1000, 150)])).toEqual([
      { year_end: '2025-12-31', operating: 15, net: 5, cash: null },
    ]);
  });

  it('has none without a revenue above zero, never a margin of 0', () => {
    const [none, zero, loss] = marginsOf([
      year('2023-12-31', null, 10),
      year('2024-12-31', 0, 10),
      year('2025-12-31', -5, 10),
    ]);
    for (const row of [none, zero, loss]) expect([row.operating, row.net]).toEqual([null, null]);
  });

  it('keeps a loss negative', () => {
    expect(marginsOf([year('2025-12-31', 200, -30)])[0].operating).toBe(-15);
    expect(fmtMargin(-15)).toBe('-15.0%');
    expect(fmtMargin(null)).toBe('Not available');
  });
});
