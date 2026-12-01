'use client';

import React from 'react';
import { panelState, type PanelInput } from '@/lib/panelState';

/**
 * Shared loading, error and empty states.
 *
 * Several pages swallowed failures into an empty list, so a provider outage
 * rendered a blank page that read as "there is nothing here".
 */

export function Spinner({ className = '' }: { className?: string }) {
  return (
    <div
      role="status"
      aria-label="Loading"
      className={`animate-spin h-8 w-8 border-[3px] border-blue-500 border-t-transparent rounded-full ${className}`}
    />
  );
}

export function LoadingBlock({ label = 'Loading…' }: { label?: string }) {
  return (
    <div className="flex flex-col items-center justify-center py-12 gap-3">
      <Spinner />
      <p className="text-sm text-gray-400">{label}</p>
    </div>
  );
}

/** While a whole page is loading. */
export function LoadingPage() {
  return (
    <div className="bg-gray-950 text-white min-h-screen flex items-center justify-center">
      <LoadingBlock />
    </div>
  );
}

export function ErrorBlock({
  message,
  onRetry,
  retryLabel = 'Try again',
}: {
  message: string;
  onRetry?: () => void;
  retryLabel?: string;
}) {
  return (
    <div className="bg-red-500/10 border border-red-500/30 rounded-xl p-6 text-center">
      <p className="text-red-300 mb-3">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="text-sm bg-red-500/20 hover:bg-red-500/30 text-red-200 border border-red-500/40 rounded-lg px-4 py-2 transition"
        >
          {retryLabel}
        </button>
      )}
    </div>
  );
}

export function EmptyBlock({ message }: { message: string }) {
  return <p className="text-gray-400 text-center py-8">{message}</p>;
}

/** Shows the state that `panelState` picks, or the panel itself. */
export function PanelState({
  emptyMessage,
  onRetry,
  children,
  ...input
}: PanelInput & {
  emptyMessage?: string;
  onRetry?: () => void;
  children: React.ReactNode;
}) {
  const state = panelState(input);
  if (state === 'error') return <ErrorBlock message={input.error!} onRetry={onRetry} />;
  if (state === 'loading') return <LoadingBlock />;
  if (state === 'empty') return <EmptyBlock message={emptyMessage || 'Nothing to show.'} />;
  return <>{children}</>;
}
