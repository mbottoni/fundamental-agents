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
import { AXIS_TICK, CHART_MARGINS, COLORS, GRID } from './chartTheme';

export default function DividendChart({ data }: { data: { date: string; dividend: number }[] }) {
  if (!data.length) return <p className="text-gray-500 text-sm">No dividend data.</p>;

  const sorted = [...data].sort((a, b) => a.date.localeCompare(b.date));

  return (
    <ResponsiveContainer width="100%" height={250}>
      <BarChart data={sorted} margin={CHART_MARGINS}>
        <CartesianGrid {...GRID} />
        <XAxis dataKey="date" tick={AXIS_TICK} tickLine={false} axisLine={false}
          tickFormatter={(d) => { const parts = d.split('-'); return `${parts[0].slice(2)}Q${Math.ceil(parseInt(parts[1]) / 3)}`; }}
        />
        <YAxis tick={AXIS_TICK} tickLine={false} axisLine={false}
          tickFormatter={(v) => `$${v.toFixed(2)}`}
        />
        <Tooltip
          contentStyle={{ backgroundColor: '#111827', border: '1px solid #1f2937', borderRadius: '12px', fontSize: '12px' }}
          formatter={(v: number | undefined) => [`$${(v ?? 0).toFixed(4)}`, 'Dividend'] as [string, string]}
        />
        <Bar dataKey="dividend" fill={COLORS.emerald} radius={[4, 4, 0, 0]} barSize={16} />
      </BarChart>
    </ResponsiveContainer>
  );
}
