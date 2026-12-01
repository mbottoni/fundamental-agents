'use client';

import React from 'react';
import {
  BarChart,
  Bar,
  Cell,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
} from 'recharts';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import type { ChartData } from '@/types';
import ChartTable from './ChartTable';
import ChartTooltip from './ChartTooltip';
import RangeBar from './RangeBar';
import { AXIS_TICK, CHART_MARGINS, COLORS, LABEL_TICK } from './chartTheme';
import { fmtCurrency } from './format';

export default function DCFComparison({ dcf }: { dcf: ChartData['dcf'] }) {
  const reducedMotion = useReducedMotion();
  if (!dcf.intrinsic_value || !dcf.current_price) return null;

  const upside = ((dcf.intrinsic_value - dcf.current_price) / dcf.current_price) * 100;
  const isUndervalued = upside > 0;

  const barData = [
    { name: 'Current Price', value: dcf.current_price, fill: COLORS.gray },
    { name: 'Intrinsic Value (DCF)', value: dcf.intrinsic_value, fill: isUndervalued ? COLORS.emerald : COLORS.red },
  ];

  return (
    <div className="space-y-4">
      <div className="flex items-baseline gap-3">
        <span className={`text-3xl font-bold ${isUndervalued ? 'text-emerald-400' : 'text-red-400'}`}>
          {upside > 0 ? '+' : ''}{upside.toFixed(1)}%
        </span>
        <span className="text-gray-400 text-sm">{isUndervalued ? 'upside potential' : 'overvalued'}</span>
      </div>
      <ResponsiveContainer width="100%" height={100}>
        <BarChart data={barData} layout="vertical" margin={{ ...CHART_MARGINS, left: 130 }}>
          <XAxis type="number" tick={AXIS_TICK} />
          <YAxis type="category" dataKey="name" tick={LABEL_TICK} width={130} />
          <Tooltip isAnimationActive={!reducedMotion} content={<ChartTooltip formatter={fmtCurrency} />} />
          <Bar dataKey="value" radius={[0, 6, 6, 0]} barSize={24} isAnimationActive={!reducedMotion}>
            {barData.map((entry, idx) => (
              <Cell key={idx} fill={entry.fill} />
            ))}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
      <ChartTable
        title="Price and estimated value"
        columns={['Figure', 'Per share']}
        rows={barData.map((bar) => [bar.name, fmtCurrency(bar.value)])}
      />
      {/* A single bar implies a precision the model does not have; the grid
          shows how far the answer moves across the assumption range. */}
      {dcf.value_low != null && dcf.value_high != null && (
        <div className="pt-2">
          <div className="flex items-baseline justify-between text-xs text-gray-400 mb-2">
            <span>Across the WACC × terminal-growth grid</span>
            <span className="font-mono text-gray-300">
              {fmtCurrency(dcf.value_low)} – {fmtCurrency(dcf.value_high)}
            </span>
          </div>
          <RangeBar
            low={dcf.value_low}
            high={dcf.value_high}
            estimate={dcf.intrinsic_value}
            marker={dcf.current_price}
          />
        </div>
      )}
      <div className="flex flex-wrap gap-x-6 gap-y-1 text-xs text-gray-400">
        {dcf.wacc != null && <span>WACC: {(dcf.wacc * 100).toFixed(2)}%</span>}
        {dcf.net_debt != null && <span>Net debt: {fmtCurrency(dcf.net_debt)}</span>}
      </div>
    </div>
  );
}
