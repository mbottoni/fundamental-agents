'use client';

import Link from 'next/link';
import React, { useState } from 'react';
import PortfolioContent from '@/components/PortfolioContent';
import RatingContent from '@/components/RatingContent';
import TickerForm from '@/components/TickerForm';
import { useAuth } from '@/hooks/useAuth';
import PixelText from '../art/PixelText';
import { Button, Kit, Message, Panel, Tabs } from '../kit';

/**
 * The parts that show prices, holdings and calls are classic's own, so that
 * their privacy rules are in one place. They are drawn for a dark page, so
 * they get one: a screen on the desk.
 */
function Screen({ children }: { children: React.ReactNode }) {
  return <div className="space-y-6 bg-gray-950 p-0 text-white sm:p-6">{children}</div>;
}

function DeskFrame({ title, children }: { title: string; children: React.ReactNode }) {
  const { logout } = useAuth();
  return (
    <Kit>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <nav className="mb-6 flex flex-wrap items-center justify-between gap-6">
          <Link href="/office" className="font-semibold underline underline-offset-4">
            Back to the office
          </Link>
          <Button onClick={logout}>Log Out</Button>
        </nav>
        <h1 className="mb-4">
          <PixelText text={title} size={4} />
        </h1>
        <div className="mb-6">
          <Message>
            Only you can see what is at your desk. Calls come from your own prices, and are
            never in a report.
          </Message>
        </div>
        {children}
      </main>
    </Kit>
  );
}

/** Your desk: your portfolio, and the ratings with your own prices (#154). */
export function OfficeDesk() {
  const [tab, setTab] = useState('portfolio');
  return (
    <DeskFrame title="Your desk">
      <Tabs
        label="Your desk"
        selected={tab}
        onSelect={setTab}
        tabs={[
          {
            id: 'portfolio',
            label: 'Portfolio',
            content: (
              <Screen>
                <p className="text-gray-400">
                  Prices are the ones you enter here or with a rating, whichever is newer. They do
                  not update by themselves.
                </p>
                <PortfolioContent />
              </Screen>
            ),
          },
          {
            id: 'ratings',
            label: 'Ratings',
            content: (
              <Panel>
                <p className="mb-4">
                  See how good a business is, from its annual filings with the SEC. Then enter a
                  share price to see whether it looks cheap or expensive.
                </p>
                <div className="bg-gray-950 p-4 text-white">
                  <TickerForm base="/office/rating" />
                </div>
              </Panel>
            ),
          },
        ]}
      />
    </DeskFrame>
  );
}

/** One company's rating, at your desk. */
export function OfficeRating({ ticker }: { ticker: string }) {
  return (
    <DeskFrame title={`${ticker} rating`}>
      <Screen>
        <div className="flex flex-col justify-between gap-4 md:flex-row md:items-center">
          <Link href="/office/desk" className="text-gray-300 underline underline-offset-4">
            Your desk
          </Link>
          <TickerForm base="/office/rating" />
        </div>
        <p className="rounded-xl border border-amber-500/20 bg-amber-500/10 px-4 py-3 text-sm text-amber-200/90">
          This score has not been tested against later returns. New reports use it too, but have
          no call, because a call needs your own price. This is not financial advice.
        </p>
        {/* The key clears one company's price form before showing the next. */}
        <RatingContent key={ticker} ticker={ticker} />
      </Screen>
    </DeskFrame>
  );
}
