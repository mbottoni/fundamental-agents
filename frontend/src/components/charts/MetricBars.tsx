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
import { useReducedMotion } from '@/hooks/useReducedMotion';
import type { BarDataPoint } from '@/types';
import ChartTable from './ChartTable';
import ChartTooltip from './ChartTooltip';
import { AXIS_TICK, CHART_MARGINS, GRID, LABEL_TICK } from './chartTheme';
import { fmtPct } from './format';

export default function MetricBars({ title, data, color, formatter = fmtPct }: {
  title: string;
  data: BarDataPoint[];
  color: string;
  formatter?: (v: number) => string;
}) {
  const reducedMotion = useReducedMotion();
  const filtered = data.filter(d => d.value != null);
  if (!filtered.length) return <p className="text-gray-400 text-sm">No data available.</p>;

  return (
    <>
    <ResponsiveContainer width="100%" height={filtered.length * 44 + 20}>
      <BarChart data={filtered} layout="vertical" margin={{ ...CHART_MARGINS, left: 80 }}>
        <CartesianGrid {...GRID} horizontal={false} />
        <XAxis type="number" tick={AXIS_TICK} />
        <YAxis type="category" dataKey="name" tick={LABEL_TICK} width={80} />
        <Tooltip isAnimationActive={!reducedMotion} content={<ChartTooltip formatter={formatter} />} />
        <Bar dataKey="value" fill={color} radius={[0, 4, 4, 0]} barSize={20} isAnimationActive={!reducedMotion} />
      </BarChart>
    </ResponsiveContainer>
    <ChartTable
      title={title}
      columns={['Measure', 'Value']}
      rows={filtered.map((d) => [d.name, d.value != null ? formatter(d.value) : 'N/A'])}
    />
    </>
  );
}
