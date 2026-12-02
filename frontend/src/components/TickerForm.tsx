'use client';

import React, { useState } from 'react';
import { useRouter } from 'next/navigation';

/** Goes to a company's rating page, in classic or in the office. */
export default function TickerForm({ base = '/rating' }: { base?: string }) {
  const router = useRouter();
  const [ticker, setTicker] = useState('');

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const value = ticker.trim().toUpperCase();
    if (value) router.push(`${base}/${encodeURIComponent(value)}`);
  };

  return (
    <form onSubmit={submit} className="flex gap-3 max-w-md">
      <label htmlFor="ticker" className="sr-only">
        Ticker
      </label>
      <input
        id="ticker"
        value={ticker}
        onChange={(e) => setTicker(e.target.value)}
        placeholder="Ticker, such as AAPL"
        maxLength={10}
        required
        className="input-field"
      />
      <button
        type="submit"
        className="bg-blue-600 hover:bg-blue-500 text-white font-medium px-5 rounded-xl whitespace-nowrap transition"
      >
        Look up
      </button>
    </form>
  );
}
