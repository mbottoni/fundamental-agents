'use client';

import React from 'react';
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import { monthAndYear } from '@/lib/dates';
import type { YearFigures } from '@/types';
import ChartTable from './ChartTable';
import ChartTooltip from './ChartTooltip';
import { AXIS_TICK, CHART_MARGINS, COLORS, GRID, ZERO_LINE } from './chartTheme';
import { fmtMargin, MARGIN_LINES, marginsOf, type MarginKey } from './margins';

/** Each line also has its own pattern, so that colour is not the only difference. */
const STYLE: Record<MarginKey, { color: string; dash?: string }> = {
  operating: { color: COLORS.blue },
  net: { color: COLORS.amber, dash: '6 4' },
  cash: { color: COLORS.emerald, dash: '2 3' },
};

/** The margins of each year, so that their direction can be seen. */
export default function MarginLines({ years }: { years: YearFigures[] }) {
  const reducedMotion = useReducedMotion();
  const rows = marginsOf(years);
  const shown = MARGIN_LINES.filter(({ key }) => rows.some((row) => row[key] != null));

  return (
    <div>
      {shown.length === 0 ? (
        <p className="text-sm text-gray-400">
          Not available: no year has the figures and a revenue above zero.
        </p>
      ) : (
        <ResponsiveContainer width="100%" height={220}>
          <LineChart data={rows} margin={CHART_MARGINS}>
            <CartesianGrid {...GRID} vertical={false} />
            <XAxis
              dataKey="year_end"
              tick={AXIS_TICK}
              tickFormatter={monthAndYear}
              tickLine={false}
              axisLine={false}
              interval={0}
              // Room for the first and last dates, which are under the end points.
              padding={{ left: 24, right: 24 }}
            />
            <YAxis
              tick={AXIS_TICK}
              tickFormatter={(value: number) => `${value}%`}
              tickLine={false}
              axisLine={false}
              width={44}
            />
            <ReferenceLine y={0} stroke={ZERO_LINE} />
            <Tooltip
              isAnimationActive={!reducedMotion}
              content={<ChartTooltip formatter={fmtMargin} />}
            />
            {/* In the order of the lines, not by name. */}
            <Legend wrapperStyle={{ fontSize: 12 }} itemSorter={null} />
            {shown.map(({ key, label }) => (
              <Line
                key={key}
                dataKey={key}
                name={label}
                stroke={STYLE[key].color}
                strokeDasharray={STYLE[key].dash}
                strokeWidth={2}
                dot={{ r: 4, fill: STYLE[key].color }}
                // A missing year is a gap, not a line through it.
                connectNulls={false}
                isAnimationActive={!reducedMotion}
              />
            ))}
          </LineChart>
        </ResponsiveContainer>
      )}
      <ChartTable
        title="Margins"
        columns={['Year ended', ...MARGIN_LINES.map(({ label }) => label)]}
        rows={[...rows]
          .reverse()
          .map((row) => [row.year_end, ...MARGIN_LINES.map(({ key }) => fmtMargin(row[key]))])}
      />
    </div>
  );
}
