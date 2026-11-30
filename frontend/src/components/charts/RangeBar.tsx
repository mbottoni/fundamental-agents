'use client';

import React from 'react';
import { fmtCurrency } from './format';

/**
 * The span of DCF outcomes across the assumption grid, with the point estimate
 * and the market price marked on it.
 */
export default function RangeBar({
  low,
  high,
  estimate,
  marker,
}: {
  low: number;
  high: number;
  estimate: number | null;
  marker: number | null;
}) {
  // Pad the axis so a value sitting at an edge is still visible.
  const min = Math.min(low, marker ?? low, estimate ?? low);
  const max = Math.max(high, marker ?? high, estimate ?? high);
  const span = max - min || 1;
  const pad = span * 0.06;
  const axisMin = min - pad;
  const axisSpan = max - min + pad * 2;
  const pct = (v: number) => ((v - axisMin) / axisSpan) * 100;

  return (
    <div className="relative h-10">
      <div className="absolute inset-x-0 top-3 h-2 rounded-full bg-white/5" />
      <div
        className="absolute top-3 h-2 rounded-full bg-blue-500/30"
        style={{ left: `${pct(low)}%`, width: `${pct(high) - pct(low)}%` }}
      />
      {estimate != null && (
        <div
          className="absolute top-1.5 h-5 w-1 rounded bg-blue-400"
          style={{ left: `${pct(estimate)}%` }}
          title={`DCF estimate ${fmtCurrency(estimate)}`}
        />
      )}
      {marker != null && (
        <>
          <div
            className="absolute top-1.5 h-5 w-1 rounded bg-amber-400"
            style={{ left: `${pct(marker)}%` }}
            title={`Current price ${fmtCurrency(marker)}`}
          />
          <span
            className="absolute top-8 text-[10px] text-amber-400 -translate-x-1/2 whitespace-nowrap"
            style={{ left: `${pct(marker)}%` }}
          >
            price
          </span>
        </>
      )}
    </div>
  );
}
