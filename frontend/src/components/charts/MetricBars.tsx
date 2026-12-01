'use client';

import React from 'react';
import {
  BarChart,
  Bar,
  ReferenceLine,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from 'recharts';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import type { BarDataPoint } from '@/types';
import ChartTable from './ChartTable';
import ChartTooltip from './ChartTooltip';
import {
  AXIS_TICK,
  barDomain,
  CHART_MARGINS,
  GRID,
  LABEL_TICK,
  ZERO_LINE,
} from './chartTheme';
import { fmtPct } from './format';

export default function MetricBars({ title, data, color, formatter = fmtPct, labelWidth, unit, showMissing }: {
  title: string;
  data: BarDataPoint[];
  color: string;
  formatter?: (v: number) => string;
  /** Room for the names, when they are too long for the usual space. */
  labelWidth?: number;
  /** Shown on the scale, such as "%". */
  unit?: string;
  /** Name the figures that are missing, instead of leaving them out. */
  showMissing?: boolean;
}) {
  const reducedMotion = useReducedMotion();
  const filtered = data.filter(d => d.value != null);
  const missing = showMissing ? data.filter(d => d.value == null) : [];
  const hasNegative = filtered.some(d => d.value != null && d.value < 0);
  if (!filtered.length) return <p className="text-gray-400 text-sm">No data available.</p>;

  return (
    <>
    <ResponsiveContainer width="100%" height={filtered.length * 44 + 20}>
      <BarChart data={filtered} layout="vertical" margin={{ ...CHART_MARGINS, left: labelWidth ? 0 : 80 }}>
        <CartesianGrid {...GRID} horizontal={false} />
        <XAxis
          type="number"
          domain={barDomain(filtered.map((d) => d.value))}
          tick={AXIS_TICK}
          unit={unit}
        />
        <YAxis type="category" dataKey="name" tick={LABEL_TICK} width={labelWidth ?? 80} />
        {hasNegative && <ReferenceLine x={0} stroke={ZERO_LINE} />}
        <Tooltip isAnimationActive={!reducedMotion} content={<ChartTooltip formatter={formatter} />} />
        <Bar dataKey="value" fill={color} radius={[0, 4, 4, 0]} barSize={20} isAnimationActive={!reducedMotion} />
      </BarChart>
    </ResponsiveContainer>
    {missing.length > 0 && (
      <p className="text-xs text-gray-400 mt-2">
        Not available: {missing.map((d) => d.name).join('; ')}
      </p>
    )}
    <ChartTable
      title={title}
      columns={['Measure', 'Value']}
      rows={[...filtered, ...missing].map((d) => [
        d.name,
        d.value != null ? formatter(d.value) : 'Not available',
      ])}
    />
    </>
  );
}
