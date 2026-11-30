'use client';

import React from 'react';

export default function TrendSignals({ signals }: { signals: string[] }) {
  if (!signals.length) return null;

  return (
    <div className="space-y-2">
      {signals.map((s, i) => {
        const isBullish = s.toLowerCase().includes('bullish');
        const isBearish = s.toLowerCase().includes('bearish');
        const color = isBullish ? 'text-emerald-400' : isBearish ? 'text-red-400' : 'text-gray-300';
        const bg = isBullish ? 'bg-emerald-500/5' : isBearish ? 'bg-red-500/5' : 'bg-white/5';
        return (
          <div key={i} className={`${bg} rounded-lg px-4 py-2.5 border border-white/5 flex items-center gap-3`}>
            <span className={`text-lg ${isBullish ? 'text-emerald-400' : isBearish ? 'text-red-400' : 'text-gray-400'}`}>
              {isBullish ? '↑' : isBearish ? '↓' : '→'}
            </span>
            <span className={`text-sm ${color}`}>{s}</span>
          </div>
        );
      })}
    </div>
  );
}
