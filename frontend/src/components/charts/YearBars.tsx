'use client';

import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import { monthAndYear } from '@/lib/dates';
import type { YearFigures } from '@/types';
import ChartTooltip from './ChartTooltip';
import { AXIS_TICK, BAR_FILL, barDomain, CHART_MARGINS, GRID, ZERO_LINE } from './chartTheme';
import { fmtAmount, fmtShort } from './format';

/**
 * One figure over the past years, on its own scale.
 *
 * Revenue and profit are not put on one scale: revenue can be several times
 * larger, and profit would be too small to read.
 */
export default function YearBars({
  title,
  field,
  years,
  currency,
}: {
  title: string;
  field: Exclude<keyof YearFigures, 'year_end'>;
  /** Oldest first. */
  years: YearFigures[];
  currency: string | null;
}) {
  const reducedMotion = useReducedMotion();
  const newest = years[years.length - 1];
  // A missing year keeps its place and has no bar. A bar of 0 would be a figure.
  const missing = years.filter((year) => year[field] == null);
  const isEmpty = missing.length === years.length;

  return (
    <div>
      <h3 className="text-sm font-medium text-gray-300">{title}</h3>
      {isEmpty && (
        <p className="text-sm text-gray-400">Not available for any of these years.</p>
      )}
      {newest && !isEmpty && (
        <p className="text-lg font-semibold text-white">
          {fmtAmount(newest[field], currency)}{' '}
          <span className="text-sm font-normal text-gray-400">
            {monthAndYear(newest.year_end)}
          </span>
        </p>
      )}
      {!isEmpty && (
        <ResponsiveContainer width="100%" height={180}>
          <BarChart data={years} margin={CHART_MARGINS}>
            <CartesianGrid {...GRID} vertical={false} />
            {/* By the whole date: two years can end in one calendar year, such
                as 2022-01-01 and 2022-12-31. */}
            <XAxis
              dataKey="year_end"
              tick={AXIS_TICK}
              tickFormatter={monthAndYear}
              tickLine={false}
              axisLine={false}
              interval={0}
            />
            <YAxis
              domain={barDomain(years.map((year) => year[field]))}
              tick={AXIS_TICK}
              tickFormatter={fmtShort}
              tickLine={false}
              axisLine={false}
              width={48}
            />
            <ReferenceLine y={0} stroke={ZERO_LINE} />
            <Tooltip
              isAnimationActive={!reducedMotion}
              cursor={{ fill: 'rgba(255,255,255,0.04)' }}
              content={<ChartTooltip formatter={(v: number) => fmtAmount(v, currency)} />}
            />
            <Bar
              dataKey={field}
              name={title}
              fill={BAR_FILL}
              radius={[4, 4, 0, 0]}
              maxBarSize={24}
              isAnimationActive={!reducedMotion}
            />
          </BarChart>
        </ResponsiveContainer>
      )}
      {missing.length > 0 && !isEmpty && (
        <p className="text-xs text-gray-400">
          Not available: {missing.map((year) => monthAndYear(year.year_end)).join(', ')}
        </p>
      )}
    </div>
  );
}
