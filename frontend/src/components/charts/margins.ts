/** Each year's margins, from its own figures. Shared by the chart and its table. */
import type { YearFigures } from '@/types';

export const MARGIN_LINES = [
  { key: 'operating', field: 'operating_income', label: 'Operating margin' },
  { key: 'net', field: 'net_income', label: 'Net margin' },
  { key: 'cash', field: 'free_cash_flow', label: 'Free cash flow margin' },
] as const;

export type MarginKey = (typeof MARGIN_LINES)[number]['key'];
export type YearMargins = { year_end: string } & Record<MarginKey, number | null>;

/** In percent. None without a figure, or without a revenue above zero. */
export function marginsOf(years: YearFigures[]): YearMargins[] {
  return years.map((year) => {
    const row = { year_end: year.year_end } as YearMargins;
    for (const { key, field } of MARGIN_LINES) {
      const part = year[field];
      row[key] =
        part != null && year.revenue != null && year.revenue > 0
          ? (part / year.revenue) * 100
          : null;
    }
    return row;
  });
}

export const fmtMargin = (value: number | null) =>
  value == null ? 'Not available' : `${value.toFixed(1)}%`;
