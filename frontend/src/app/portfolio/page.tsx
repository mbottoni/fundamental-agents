'use client';

import React from 'react';
import AppNav from '@/components/AppNav';
import PortfolioContent from '@/components/PortfolioContent';
import RequireAuth from '@/components/RequireAuth';

export default function PortfolioPage() {
  return (
    <RequireAuth>
      <div className="bg-gray-950 text-white min-h-screen">
        <AppNav />
        <main className="max-w-4xl mx-auto px-6 py-8 space-y-6">
          <div>
            <h1 className="text-3xl font-bold">Your portfolio</h1>
            <p className="text-gray-400 mt-2">
              Other users cannot see it. Prices are the ones you enter here or on the Ratings
              page, whichever is newer. They do not update by themselves.
            </p>
          </div>
          <PortfolioContent />
        </main>
      </div>
    </RequireAuth>
  );
}
