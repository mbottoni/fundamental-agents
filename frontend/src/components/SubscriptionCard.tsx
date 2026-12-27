'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import { PanelState } from '@/components/PageState';
import { useApi } from '@/hooks/useApi';
import api from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';
import type {
  AccountSubscription,
  BillingPage,
  PortalSession,
  SubscriptionView,
} from '@/types';

/** What Stripe's word for each status means for the person who has it. */
const PROBLEMS: Record<string, string> = {
  past_due: 'A payment is late, so this subscription does not give Premium. Check the card on Stripe’s page.',
  unpaid: 'Payments have failed, so this subscription does not give Premium. Check the card on Stripe’s page.',
  paused: 'This subscription is paused, so it does not give Premium.',
  incomplete: 'The first payment has not gone through, so this subscription does not give Premium.',
};
const UNKNOWN = 'We cannot show how this subscription is doing. Check it on Stripe’s page.';

/** The date is a time, not a calendar day, so it is right to show it locally. */
const day = (time: string) =>
  new Date(time).toLocaleDateString(undefined, { year: 'numeric', month: 'long', day: 'numeric' });

function describe({ status, period_end: end }: SubscriptionView): string {
  // Only these two. Otherwise the date can end a period nobody has paid for.
  // It is not the next payment: a cancelled subscription has one too.
  if (status === 'active') return end ? `Active. Paid until ${day(end)}.` : 'Active.';
  if (status === 'trialing') return end ? `Free trial until ${day(end)}.` : 'Free trial.';
  return PROBLEMS[status] ?? UNKNOWN;
}

function summary({ plan, by_address: byAddress, pages }: AccountSubscription): string {
  const count = pages.flatMap((page) => page.subscriptions).length;
  if (byAddress) {
    return count
      ? 'You were given Premium, so you do not need to pay for it. But you also have a subscription, which can still be charged.'
      : 'You were given Premium, so there is no payment for it.';
  }
  if (plan === 'premium') return count ? '' : 'We have no subscription on record for it.';
  if (count) return '';
  return pages.length ? 'Your subscription has ended.' : '';
}

export default function SubscriptionCard() {
  const { data, error, loading, reload } = useApi<AccountSubscription>('/stripe/subscription', {
    failure: 'Your plan could not be loaded.',
  });
  // Which button, because there can be more than one.
  const [opening, setOpening] = useState<number | null>(null);
  const [openError, setOpenError] = useState('');

  // Going back from Stripe's page can show this one exactly as it was left,
  // which would keep the buttons turned off.
  useEffect(() => {
    const reset = () => setOpening(null);
    window.addEventListener('pageshow', reset);
    return () => window.removeEventListener('pageshow', reset);
  }, []);

  const open = async (page: BillingPage, index: number) => {
    setOpening(index);
    setOpenError('');
    try {
      const { data: session } = await api.post<PortalSession>('/stripe/portal-session', {
        subscription: page.subscription,
      });
      window.location.assign(session.url);
    } catch (err) {
      setOpenError(getErrorMessage(err, 'Stripe’s page could not be opened. Please try again.'));
      setOpening(null);
    }
  };

  const pages = data?.pages ?? [];
  const count = pages.flatMap((page) => page.subscriptions).length;
  const explanation = data && summary(data);

  return (
    <PanelState loading={loading} error={error} isEmpty={false} emptyMessage="" onRetry={reload}>
      {data && (
        <div className="space-y-4">
          <p className="text-lg font-medium">{data.plan === 'premium' ? 'Premium' : 'Free'}</p>
          {explanation && <p className="text-gray-400 text-sm">{explanation}</p>}
          {count > 1 && (
            <p className="text-amber-300 text-sm">
              You have {count} subscriptions, and each one can be charged. To pay for only one,
              cancel the others on Stripe’s page.
            </p>
          )}
          {pages.map((page, index) => {
            const label = page.subscriptions.length
              ? 'Manage my subscription'
              : 'See my past payments';
            return (
              <div key={page.subscription ?? 'saved'} className="space-y-3">
                {page.subscriptions.map((subscription, i) => (
                  <p key={i} className="text-gray-300 text-sm">
                    {count > 1 && `${pages.slice(0, index).flatMap((p) => p.subscriptions).length + i + 1}. `}
                    {describe(subscription)}
                  </p>
                ))}
                <button
                  onClick={() => open(page, index)}
                  disabled={opening !== null}
                  className="border border-white/10 hover:bg-white/5 disabled:opacity-50 text-gray-200 px-5 py-3 rounded-xl transition"
                >
                  {opening === index
                    ? 'Opening…'
                    : pages.length > 1
                      ? `${label} (page ${index + 1} of ${pages.length})`
                      : label}
                </button>
              </div>
            );
          })}
          {openError && (
            <p role="alert" className="text-red-300 text-sm">
              {openError}
            </p>
          )}
          {pages.length > 0 && (
            <p className="text-gray-400 text-sm">
              On Stripe’s page you can cancel, change your card and see your payments. A change made
              there can take a minute to show here.
            </p>
          )}
          {data.plan === 'free' && count === 0 && (
            <Link href="/pricing" className="inline-block py-1 text-blue-400 hover:text-blue-300 text-sm underline">
              See what Premium has
            </Link>
          )}
        </div>
      )}
    </PanelState>
  );
}
