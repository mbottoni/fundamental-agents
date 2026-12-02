'use client';

import React from 'react';
import AlertsContent from '@/components/AlertsContent';
import AppNav from '@/components/AppNav';
import RequireAuth from '@/components/RequireAuth';

export default function AlertsPage() {
  return (
    <RequireAuth>
      <div className="bg-gray-950 text-white min-h-screen">
        <AppNav />

        <AlertsContent
          heading={
            <div>
              <h1 className="text-3xl font-bold">Alerts</h1>
              <p className="text-gray-400 mt-1">
                What your watchlist has noticed since you last looked.
              </p>
            </div>
          }
        />
      </div>
    </RequireAuth>
  );
}
