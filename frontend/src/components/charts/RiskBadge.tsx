'use client';

import React from 'react';

export default function RiskBadge({ rating }: { rating: string }) {
  const config: Record<string, { bg: string; text: string; label: string }> = {
    low: { bg: 'bg-emerald-500/10 border-emerald-500/30', text: 'text-emerald-400', label: 'Low Risk' },
    moderate: { bg: 'bg-amber-500/10 border-amber-500/30', text: 'text-amber-400', label: 'Moderate Risk' },
    high: { bg: 'bg-orange-500/10 border-orange-500/30', text: 'text-orange-400', label: 'High Risk' },
    very_high: { bg: 'bg-red-500/10 border-red-500/30', text: 'text-red-400', label: 'Very High Risk' },
  };
  const c = config[rating] || config['moderate'];
  return (
    <span className={`inline-flex items-center px-4 py-1.5 rounded-full border text-sm font-semibold ${c.bg} ${c.text}`}>
      {c.label}
    </span>
  );
}
