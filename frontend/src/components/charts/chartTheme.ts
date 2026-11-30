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
