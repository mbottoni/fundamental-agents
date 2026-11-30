'use client';

import React from 'react';
import {
  BarChart,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
} from 'recharts';
import type { BarDataPoint } from '@/types';
import ChartTooltip from './ChartTooltip';
import { AXIS_TICK, CHART_MARGINS, GRID, LABEL_TICK } from './chartTheme';
import { fmtPct } from './format';

export default function MetricBars({ data, color, formatter }: {
  data: BarDataPoint[];
  color: string;
  formatter?: (v: number) => string;
}) {
  const filtered = data.filter(d => d.value != null);
  if (!filtered.length) return <p className="text-gray-500 text-sm">No data available.</p>;

  return (
    <ResponsiveContainer width="100%" height={filtered.length * 44 + 20}>
      <BarChart data={filtered} layout="vertical" margin={{ ...CHART_MARGINS, left: 80 }}>
        <CartesianGrid {...GRID} horizontal={false} />
        <XAxis type="number" tick={AXIS_TICK} />
        <YAxis type="category" dataKey="name" tick={LABEL_TICK} width={80} />
        <Tooltip content={<ChartTooltip formatter={formatter || fmtPct} />} />
        <Bar dataKey="value" fill={color} radius={[0, 4, 4, 0]} barSize={20} />
      </BarChart>
    </ResponsiveContainer>
  );
}
