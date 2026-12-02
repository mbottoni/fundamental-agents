'use client';

import React from 'react';
import { useParams } from 'next/navigation';
import AppNav from '@/components/AppNav';
import RatingContent from '@/components/RatingContent';
import RequireAuth from '@/components/RequireAuth';
import TickerForm from '@/components/TickerForm';

function RatingPageContent() {
  const params = useParams();
  // Next.js leaves the parameter encoded.
  let ticker = params.ticker as string;
  try {
    ticker = decodeURIComponent(ticker);
  } catch {
    // Not valid encoding, so not a ticker either: the API will say so.
  }
  ticker = ticker.toUpperCase();

  return (
    <div className="bg-gray-950 text-white min-h-screen">
      <AppNav />
      <main className="max-w-4xl mx-auto px-6 py-8 space-y-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <h1 className="text-3xl font-bold">{ticker} rating</h1>
          <TickerForm />
        </div>
        <p className="text-sm text-amber-200/90 bg-amber-500/10 border border-amber-500/20 rounded-xl px-4 py-3">
          This score has not been tested against later returns. New reports use it too, but have
          no call, because a call needs your own price. This is not financial advice.
        </p>
        {/* The key clears one company's price form before showing the next. */}
        <RatingContent key={ticker} ticker={ticker} />
      </main>
    </div>
  );
}

export default function RatingPage() {
  return (
    <RequireAuth>
      <RatingPageContent />
    </RequireAuth>
  );
}
