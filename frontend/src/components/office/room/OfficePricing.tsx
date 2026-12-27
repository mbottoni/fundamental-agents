'use client';

import Link from 'next/link';
import React from 'react';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import { useAuth } from '@/hooks/useAuth';
import { useCheckout } from '@/hooks/useCheckout';
import { LEGAL_LINKS, NOT_ADVICE } from '@/lib/legalText';
import { FEATURE_SECTIONS, PLANS } from '@/lib/pricingText';
import PixelText from '../art/PixelText';
import { Button, ButtonLink, Kit, Message, Panel, Table } from '../kit';

/** The pricing page in the office (#156). Its plans and checkout are classic's own. */
export default function OfficePricing() {
  const { isAuthenticated } = useAuth();
  const { checkout, isLoading, error } = useCheckout();
  const shown = (value: boolean | string) =>
    typeof value === 'string' ? value : value ? 'Yes' : 'No';

  return (
    <Kit>
      <header className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-4 pt-6">
        <Link href="/">
          <PixelText text="StockAnalyzer" size={3} />
        </Link>
        <nav aria-label="Site" className="flex flex-wrap items-center gap-x-5 gap-y-3">
          {isAuthenticated ? (
            <ButtonLink href="/office">Back to the office</ButtonLink>
          ) : (
            <>
              <Link href="/login" className="underline underline-offset-4">
                Log In
              </Link>
              <ButtonLink href="/register" kind="primary">
                Sign Up
              </ButtonLink>
            </>
          )}
        </nav>
      </header>

      <main className="mx-auto max-w-5xl px-4 pb-12 pt-8">
        <h1 className="mb-3">
          <PixelText text="Pricing" size={4} />
        </h1>
        <p className="mb-8 text-lg">Start free. Upgrade when you need unlimited analyses.</p>

        <ul className="mb-10 grid gap-6 md:grid-cols-2">
          {PLANS.map((plan) => (
            <li key={plan.id}>
              <Panel className="flex h-full flex-col">
                <h2 className="text-2xl font-bold">{plan.name}</h2>
                <p className="mb-3 text-[var(--soft)]">{plan.analyses}</p>
                <p className="mb-6 text-4xl font-bold">
                  {plan.price}
                  <span className="ml-2 text-base font-normal text-[var(--soft)]">
                    {plan.period}
                  </span>
                </p>
                <div className="mt-auto">
                  {plan.id === 'free' ? (
                    isAuthenticated ? (
                      <p className="font-semibold">Every account starts with this.</p>
                    ) : (
                      <ButtonLink href="/register">{plan.cta}</ButtonLink>
                    )
                  ) : (
                    <>
                      <Button kind="primary" onClick={checkout} disabled={isLoading}>
                        {isLoading ? 'Opening the payment page…' : plan.cta}
                      </Button>
                      {error && (
                        <div className="mt-4">
                          <Message kind="bad">{error}</Message>
                        </div>
                      )}
                    </>
                  )}
                </div>
              </Panel>
            </li>
          ))}
        </ul>

        <Panel>
          <h2 className="mb-4 text-2xl font-bold">What each plan has</h2>
          {FEATURE_SECTIONS.map((section) => (
            <section key={section.title} className="mb-6 last:mb-0">
              <Table
                caption={`${section.title}: ${section.subtitle}`}
                columns={[{ label: 'What' }, { label: 'Free' }, { label: 'Premium' }]}
                rows={section.features.map((feature) => ({
                  key: feature.name,
                  cells: [feature.name, shown(feature.free), shown(feature.premium)],
                }))}
              />
            </section>
          ))}
        </Panel>
      </main>

      <footer className="mx-auto flex max-w-5xl flex-wrap items-center justify-between gap-4 px-4 pb-8">
        <p>{NOT_ADVICE}</p>
        <ul className="flex flex-wrap gap-x-6 gap-y-2">
          {LEGAL_LINKS.map((link) => (
            <li key={link.href}>
              <Link href={link.href} className="underline underline-offset-4">
                {link.label}
              </Link>
            </li>
          ))}
        </ul>
        <InterfaceSwitch to="classic" className="underline underline-offset-4" />
      </footer>
    </Kit>
  );
}
