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
import type { ChartData } from '@/types';
import ChartTooltip from './ChartTooltip';
import { COLORS } from './chartTheme';

export default function SentimentDonut({ data, score }: { data: ChartData['sentiment']; score: number }) {
  const reducedMotion = useReducedMotion();
  const total = data.reduce((s, d) => s + d.value, 0);
  if (!total) return <p className="text-gray-400 text-sm">No sentiment data.</p>;

  const label = score > 0.05 ? 'Positive' : score < -0.05 ? 'Negative' : 'Neutral';
  const labelColor = score > 0.05 ? COLORS.emerald : score < -0.05 ? COLORS.red : COLORS.gray;

  return (
    <div className="flex items-center gap-8">
      <ResponsiveContainer width={180} height={180}>
        <PieChart>
          <Pie
            data={data}
            cx="50%"
            cy="50%"
            innerRadius={50}
            outerRadius={80}
            paddingAngle={3}
            dataKey="value"
            stroke="none"
            isAnimationActive={!reducedMotion}
          >
            {data.map((entry, i) => (
              <Cell key={i} fill={entry.color ?? undefined} />
            ))}
          </Pie>
          <Tooltip isAnimationActive={!reducedMotion} content={<ChartTooltip />} />
        </PieChart>
      </ResponsiveContainer>
      <div className="space-y-3">
        <div>
          <p className="text-sm text-gray-400">Overall Sentiment</p>
          <p className="text-2xl font-bold" style={{ color: labelColor }}>{label}</p>
          <p className="text-sm text-gray-400">Compound: {score.toFixed(3)}</p>
        </div>
        <div className="space-y-1">
          {data.map((d, i) => (
            <div key={i} className="flex items-center gap-2 text-sm">
              <span className="w-3 h-3 rounded-full" style={{ backgroundColor: d.color ?? undefined }} />
              <span className="text-gray-300">{d.name}</span>
              <span className="text-gray-400">{d.value}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
