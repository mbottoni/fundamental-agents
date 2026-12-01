'use client';

import React from 'react';
import {
  ResponsiveContainer,
  RadialBarChart,
  RadialBar,
  PolarAngleAxis,
} from 'recharts';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import { COLORS } from './chartTheme';

export default function RSIGauge({ value }: { value: number | null }) {
  const reducedMotion = useReducedMotion();
  if (value == null) return <p className="text-gray-400 text-sm">RSI data unavailable.</p>;

  const color = value > 70 ? COLORS.red : value < 30 ? COLORS.emerald : COLORS.blue;
  const label = value > 70 ? 'Overbought' : value < 30 ? 'Oversold' : 'Neutral';

  const gaugeData = [{ name: 'RSI', value, fill: color }];

  return (
    <div className="flex flex-wrap items-center gap-6">
      <ResponsiveContainer width={140} height={140}>
        <RadialBarChart
          innerRadius="70%"
          outerRadius="100%"
          data={gaugeData}
          startAngle={180}
          endAngle={0}
          barSize={12}
        >
          {/* Without a fixed scale the only bar is also the longest one, so
              every reading fills the dial. */}
          <PolarAngleAxis type="number" domain={[0, 100]} tick={false} axisLine={false} />
          <RadialBar background={{ fill: 'rgba(255,255,255,0.05)' }} dataKey="value" cornerRadius={6} isAnimationActive={!reducedMotion} />
        </RadialBarChart>
      </ResponsiveContainer>
      <div>
        <p className="text-4xl font-bold" style={{ color }}>{value.toFixed(1)}</p>
        <p className="text-sm text-gray-400">{label}</p>
        <div className="flex gap-3 mt-2 text-xs text-gray-400">
          <span>{'<30 Oversold'}</span>
          <span>{'30-70 Neutral'}</span>
          <span>{'>70 Overbought'}</span>
        </div>
      </div>
    </div>
  );
}
