'use client';

import React from 'react';
import {
  Area,
  Bar,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  CartesianGrid,
  ReferenceLine,
  ComposedChart,
} from 'recharts';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import type { ChartData, PricePoint } from '@/types';
import ChartTable from './ChartTable';
import ChartTooltip from './ChartTooltip';
import { AXIS_TICK, CHART_MARGINS, COLORS, GRID } from './chartTheme';
import { fmtCurrency, shortDate } from './format';

export default function PriceChart({ data, ma }: { data: PricePoint[]; ma: ChartData['moving_averages'] }) {
  const reducedMotion = useReducedMotion();
  if (!data.length) return <p className="text-gray-400">No price data available.</p>;

  const chartData = data.map(p => ({
    date: p.date ? shortDate(p.date) : '',
    close: p.close,
    volume: p.volume || 0,
  }));

  return (
    <div className="space-y-4">
      {/* Moving average legend */}
      <div className="flex gap-4 text-xs text-gray-400">
        {ma.sma_20 && <span><span className="inline-block w-3 h-0.5 bg-blue-400 mr-1" />SMA 20: {fmtCurrency(ma.sma_20)}</span>}
        {ma.sma_50 && <span><span className="inline-block w-3 h-0.5 bg-cyan-400 mr-1" />SMA 50: {fmtCurrency(ma.sma_50)}</span>}
        {ma.sma_200 && <span><span className="inline-block w-3 h-0.5 bg-amber-400 mr-1" />SMA 200: {fmtCurrency(ma.sma_200)}</span>}
      </div>

      {/* Price area */}
      <ResponsiveContainer width="100%" height={320}>
        <ComposedChart data={chartData} margin={CHART_MARGINS}>
          <defs>
            <linearGradient id="gradPrice" x1="0" y1="0" x2="0" y2="1">
              <stop offset="5%" stopColor={COLORS.blue} stopOpacity={0.3} />
              <stop offset="95%" stopColor={COLORS.blue} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid {...GRID} />
          <XAxis dataKey="date" tick={AXIS_TICK} interval="preserveStartEnd" />
          <YAxis yAxisId="price" domain={['auto', 'auto']} tick={AXIS_TICK} />
          <YAxis yAxisId="vol" orientation="right" tick={false} />
          <Tooltip isAnimationActive={!reducedMotion} content={<ChartTooltip formatter={fmtCurrency} />} />

          <Bar yAxisId="vol" dataKey="volume" fill="rgba(96,165,250,0.08)" barSize={4} isAnimationActive={!reducedMotion} />
          <Area yAxisId="price" type="monotone" dataKey="close" stroke={COLORS.blue} fill="url(#gradPrice)" strokeWidth={2} dot={false} isAnimationActive={!reducedMotion} />

          {ma.sma_20 && <ReferenceLine yAxisId="price" y={ma.sma_20} stroke={COLORS.blue} strokeDasharray="4 4" strokeOpacity={0.5} />}
          {ma.sma_50 && <ReferenceLine yAxisId="price" y={ma.sma_50} stroke={COLORS.cyan} strokeDasharray="4 4" strokeOpacity={0.5} />}
          {ma.sma_200 && <ReferenceLine yAxisId="price" y={ma.sma_200} stroke={COLORS.amber} strokeDasharray="4 4" strokeOpacity={0.5} />}
        </ComposedChart>
      </ResponsiveContainer>
      <ChartTable
        title="Price history"
        columns={['Date', 'Closing price', 'Volume']}
        rows={data.map((p) => [
          p.date ?? 'N/A',
          fmtCurrency(p.close),
          p.volume != null ? p.volume.toLocaleString() : 'N/A',
        ])}
      />
    </div>
  );
}
