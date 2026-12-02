'use client';

import React from 'react';
import AccountSections, { SignedInAs } from '@/components/AccountSections';
import AppNav from '@/components/AppNav';
import RequireAuth from '@/components/RequireAuth';

function AccountContent() {
  return (
    <div className="bg-gray-950 text-white min-h-screen">
      <AppNav />
      <main className="max-w-4xl mx-auto px-6 py-8 space-y-6">
        <div>
          <h1 className="text-3xl font-bold">Your account</h1>
          <SignedInAs className="mt-2" />
        </div>
        <AccountSections />
      </main>
    </div>
  );
}

export default function AccountPage() {
  return (
    <RequireAuth>
      <AccountContent />
    </RequireAuth>
  );
}
