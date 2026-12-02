'use client';

import React from 'react';
import {
  PieChart,
  Pie,
  Cell,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import ChartTable from './ChartTable';
import { SEGMENT_COLORS } from './chartTheme';
import { fmtLarge } from './format';

export default function RevenueDonut({ title, data }: {
  title: string;
  data: { name: string; value: number }[];
}) {
  const reducedMotion = useReducedMotion();
  if (!data.length) return <p className="text-gray-400 text-sm">No data available.</p>;

  const total = data.reduce((s, d) => s + d.value, 0);

  return (
    <>
    <div className="flex flex-wrap items-center gap-6">
      <ResponsiveContainer width={180} height={180}>
        <PieChart>
          <Pie
            data={data}
            cx="50%"
            cy="50%"
            innerRadius={45}
            outerRadius={75}
            paddingAngle={2}
            dataKey="value"
            stroke="none"
            isAnimationActive={!reducedMotion}
          >
            {data.map((_, i) => (
              <Cell key={i} fill={SEGMENT_COLORS[i % SEGMENT_COLORS.length]} />
            ))}
          </Pie>
          <Tooltip
            isAnimationActive={!reducedMotion}
            content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const entry = payload[0].payload;
              const pct = total > 0 ? ((entry.value / total) * 100).toFixed(1) : '0';
              return (
                <div className="bg-gray-900/95 backdrop-blur-xl border border-white/10 rounded-xl px-4 py-3 shadow-2xl">
                  <p className="text-sm font-medium text-white">{entry.name}</p>
                  <p className="text-xs text-gray-400">{fmtLarge(entry.value)} ({pct}%)</p>
                </div>
              );
            }}
          />
        </PieChart>
      </ResponsiveContainer>
      <div className="space-y-1.5 flex-1 basis-40 min-w-0">
        {data.map((d, i) => {
          const pct = total > 0 ? ((d.value / total) * 100).toFixed(1) : '0';
          return (
            <div key={i} className="flex items-center gap-2 text-sm">
              <span className="w-3 h-3 rounded-full flex-shrink-0" style={{ backgroundColor: SEGMENT_COLORS[i % SEGMENT_COLORS.length] }} />
              <span className="text-gray-300 truncate">{d.name}</span>
              <span className="text-gray-400 ml-auto">{pct}%</span>
            </div>
          );
        })}
      </div>
    </div>
    <ChartTable
      title={title}
      columns={['Segment', 'Revenue', 'Share']}
      rows={data.map((d) => [
        d.name,
        fmtLarge(d.value),
        `${total > 0 ? ((d.value / total) * 100).toFixed(1) : '0'}%`,
      ])}
    />
    </>
  );
}
