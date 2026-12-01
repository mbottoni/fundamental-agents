/** Figures in a report. A missing one is N/A, never 0. */

export const fmtCurrency = (v: number | null | undefined) =>
  v != null ? `$${v.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}` : 'N/A';

export const fmtPct = (v: number | null | undefined) => (v != null ? `${v.toFixed(2)}%` : 'N/A');

export const fmtNum = (v: number | null | undefined) => (v != null ? v.toFixed(2) : 'N/A');

export const shortDate = (d: string) => {
  const parts = d.split('-');
  return `${parts[1]}/${parts[2]}`;
};

/** A large amount, such as $1.25B or $200K. Always in billions, a small one would be $0.00B. */
export const fmtLarge = (v: number) =>
  v.toLocaleString('en-US', {
    style: 'currency',
    currency: 'USD',
    notation: 'compact',
    maximumFractionDigits: 2,
  });

/** A short number for an axis, such as 1.25B or -200K. */
export const fmtShort = (v: number) =>
  v.toLocaleString('en-US', { notation: 'compact', maximumFractionDigits: 2 });

/** A short amount in any currency, such as USD 1.25B or -JPY 200M. Never assumes dollars. */
export const fmtAmount = (v: number | null | undefined, currency: string | null | undefined) =>
  v == null
    ? 'Not available'
    : `${v < 0 ? '-' : ''}${currency ? `${currency} ` : ''}${fmtShort(Math.abs(v))}`;
