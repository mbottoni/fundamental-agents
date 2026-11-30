'use client';

import React from 'react';
import AppNav from '@/components/AppNav';
import RequireAuth from '@/components/RequireAuth';
import TickerForm from '@/components/TickerForm';

export default function RatingIndexPage() {
  return (
    <RequireAuth>
      <div className="bg-gray-950 text-white min-h-screen">
        <AppNav />
        <main className="max-w-4xl mx-auto px-6 py-8 space-y-6">
          <div>
            <h1 className="text-3xl font-bold">Company ratings</h1>
            <p className="text-gray-400 mt-2">
              See how good a business is, from its annual filings with the SEC. Then enter a share
              price to see whether it looks cheap or expensive.
            </p>
          </div>
          <TickerForm />
        </main>
      </div>
    </RequireAuth>
  );
}
