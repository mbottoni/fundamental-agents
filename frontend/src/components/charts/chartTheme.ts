/** How the report's charts look, so that it can be changed in one place. */

export const COLORS = {
  blue: '#60a5fa',
  cyan: '#22d3ee',
  emerald: '#34d399',
  amber: '#fbbf24',
  red: '#f87171',
  purple: '#a78bfa',
  gray: '#6b7280',
  white: '#ffffff',
};

/**
 * Solid bars. `blue` is for lines and text: as a large area, it is too bright
 * on the dark background.
 */
export const BAR_FILL = '#3b82f6';

/** One for each slice, starting again when they run out. */
export const SEGMENT_COLORS = [
  '#60a5fa', '#34d399', '#fbbf24', '#f87171', '#a78bfa', '#22d3ee', '#fb923c', '#e879f9',
];

export const CHART_MARGINS = { top: 10, right: 10, left: 0, bottom: 0 };

export const GRID = { strokeDasharray: '3 3', stroke: 'rgba(255,255,255,0.04)' };

/** Numbers and dates along an axis. */
export const AXIS_TICK = { fill: '#6b7280', fontSize: 10 };

/** Names along an axis. */
export const LABEL_TICK = { fill: '#9ca3af', fontSize: 12 };

/** Where bars start. The number 0 can be missing: Recharts leaves some out on a phone. */
export const ZERO_LINE = '#474747';

/**
 * A scale for bars that always includes 0.
 *
 * Recharts leaves 0 out when every value is negative. Bars then start part of
 * the way along, and a loss can look several times larger than another when it
 * is not.
 */
export function barDomain(values: (number | null | undefined)[]): [number | 'auto', number | 'auto'] {
  const known = values.filter((value): value is number => value != null);
  return known.length > 0 && known.every((value) => value < 0) ? ['auto', 0] : [0, 'auto'];
}
