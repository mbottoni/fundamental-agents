'use client';

import React from 'react';
import Link from 'next/link';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import { useAuth } from '@/hooks/useAuth';
import { useCheckout } from '@/hooks/useCheckout';
import { LEGAL_LINKS, NOT_ADVICE } from '@/lib/legalText';
import { FEATURE_SECTIONS, PLANS } from '@/lib/pricingText';

export default function ClassicPricing() {
  const { isAuthenticated } = useAuth();
  const { checkout: handleCheckout, isLoading, error } = useCheckout();

  return (
    <div className="min-h-screen bg-white text-gray-900">
      {/* ── Navigation ─────────────────────────────────────── */}
      <nav className="border-b border-gray-100 bg-white">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex justify-between items-center h-16">
            <Link href="/" className="flex items-center gap-2.5">
              <div className="w-8 h-8 rounded-lg bg-brand-600 flex items-center justify-center">
                <svg className="w-4 h-4 text-white" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M13 7h8m0 0v8m0-8l-8 8-4-4-6 6" />
                </svg>
              </div>
              <span className="text-lg font-bold tracking-tight">StockAnalyzer</span>
            </Link>
            <div className="flex items-center gap-3 md:gap-4">
              {/* On a phone, as on the home page: there is no room for both. */}
              <Link
                href="/dashboard"
                className={`text-sm text-gray-500 hover:text-gray-900 transition font-medium ${isAuthenticated ? '' : 'hidden md:inline'}`}
              >
                Dashboard
              </Link>
              {!isAuthenticated && (
                <Link href="/login" className="md:hidden text-sm text-gray-500 hover:text-gray-900 transition font-medium">
                  Log In
                </Link>
              )}
              {!isAuthenticated && (
                <Link href="/register" className="text-sm bg-brand-600 hover:bg-brand-700 text-white px-4 py-1.5 md:px-5 md:py-2 rounded-lg transition font-semibold">
                  Sign Up
                </Link>
              )}
            </div>
          </div>
        </div>
      </nav>

      {/* ── Header ─────────────────────────────────────────── */}
      <div className="pt-16 pb-12 px-6 text-center">
        <h1 className="text-4xl md:text-5xl font-bold tracking-tight mb-4">
          Plans for every Investor
        </h1>
        <p className="text-gray-500 text-lg max-w-xl mx-auto">
          Start free. Upgrade when you need unlimited analyses.
        </p>
      </div>

      {/* ── Plan Cards ─────────────────────────────────────── */}
      <div className="max-w-3xl mx-auto px-6 mb-16">
        <div className="grid md:grid-cols-2 gap-6">
          {PLANS.map((plan) => (
            <div
              key={plan.id}
              className={`rounded-2xl p-8 flex flex-col relative ${
                plan.highlight
                  ? 'bg-brand-600 text-white shadow-xl shadow-brand-600/20'
                  : 'bg-white border border-gray-200'
              }`}
            >
              {plan.highlight && (
                <span className="absolute -top-3 left-1/2 -translate-x-1/2 bg-amber-400 text-amber-900 text-[10px] font-bold uppercase tracking-wider px-4 py-1 rounded-full">
                  Most Popular
                </span>
              )}
              <h2 className="text-xl font-bold mb-1">{plan.name}</h2>
              <p className={`text-sm mb-4 ${plan.highlight ? 'text-white' : 'text-gray-500'}`}>
                {plan.analyses}
              </p>
              <p className="text-4xl font-bold mb-6">
                {plan.price}
                <span className={`text-sm font-normal ml-1 ${plan.highlight ? 'text-white' : 'text-gray-500'}`}>
                  {plan.period}
                </span>
              </p>
              {plan.id === 'free' ? (
                <Link
                  href="/register"
                  className="block text-center font-semibold py-3 rounded-xl border border-gray-200 hover:bg-gray-50 transition"
                >
                  {plan.cta}
                </Link>
              ) : (
                <button
                  onClick={handleCheckout}
                  disabled={isLoading}
                  className="block w-full text-center font-semibold py-3 rounded-xl bg-white text-brand-700 hover:bg-blue-50 transition disabled:opacity-50"
                >
                  {isLoading ? 'Processing...' : plan.cta}
                </button>
              )}
              {error && plan.id === 'premium' && (
                <p className="text-red-200 text-center mt-3 text-sm">{error}</p>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* ── Feature Comparison Table ───────────────────────── */}
      <div className="max-w-4xl mx-auto px-6 pb-24">
        {/* Table header */}
        <div className="sticky top-0 bg-white z-10 border-b border-gray-200 grid grid-cols-[minmax(0,1fr)_5rem_5rem] sm:grid-cols-[1fr_120px_120px] items-end py-4">
          <div />
          <div className="text-center">
            <p className="font-bold text-sm">Free</p>
          </div>
          <div className="text-center">
            <p className="font-bold text-sm text-brand-600">Premium</p>
          </div>
        </div>

        {/* Feature sections */}
        {FEATURE_SECTIONS.map((section) => (
          <div key={section.title} className="mb-8">
            <div className="py-4 border-b border-gray-100">
              <h3 className="font-bold text-lg">{section.title}</h3>
              <p className="text-sm text-gray-500">{section.subtitle}</p>
            </div>
            {section.features.map((feature) => (
              <div
                key={feature.name}
                className="grid grid-cols-[minmax(0,1fr)_5rem_5rem] sm:grid-cols-[1fr_120px_120px] items-center py-3 border-b border-gray-50 hover:bg-gray-50/50 transition-colors"
              >
                <p className="text-sm text-gray-700 pr-4 break-words">{feature.name}</p>
                <div className="text-center">
                  <FeatureValue value={feature.free} />
                </div>
                <div className="text-center">
                  <FeatureValue value={feature.premium} highlight />
                </div>
              </div>
            ))}
          </div>
        ))}

        {/* Bottom CTA */}
        <div className="grid md:grid-cols-2 gap-6 mt-12">
          <div className="text-center">
            <p className="text-gray-500 text-sm mb-3">Free version</p>
            <Link href="/register" className="btn-secondary inline-block w-full md:w-auto">
              Get started
            </Link>
          </div>
          <div className="text-center">
            <p className="text-brand-600 text-sm font-medium mb-3">Premium version — $20/month</p>
            <button onClick={handleCheckout} disabled={isLoading} className="btn-primary w-full md:w-auto">
              {isLoading ? 'Processing...' : 'Subscribe now'}
            </button>
          </div>
        </div>
        <p className="mt-12 text-center text-sm text-gray-600">{NOT_ADVICE}</p>
        <p className="mt-4 flex flex-wrap justify-center gap-x-6 gap-y-2 text-sm">
          {LEGAL_LINKS.map((link) => (
            <Link key={link.href} href={link.href} className="text-gray-600 underline underline-offset-4">
              {link.label}
            </Link>
          ))}
          <InterfaceSwitch to="office" className="text-gray-600 underline underline-offset-4" />
        </p>
      </div>
    </div>
  );
}

/* ── Feature Value Display ─────────────────────────────────── */
function FeatureValue({ value, highlight = false }: { value: boolean | string; highlight?: boolean }) {
  if (typeof value === 'string') {
    return <span className={`text-sm font-medium ${highlight ? 'text-brand-600' : 'text-gray-700'}`}>{value}</span>;
  }
  if (value) {
    return (
      <svg className={`w-5 h-5 mx-auto ${highlight ? 'text-brand-600' : 'text-emerald-500'}`} fill="none" stroke="currentColor" viewBox="0 0 24 24">
        <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2.5} d="M5 13l4 4L19 7" />
      </svg>
    );
  }
  return (
    <svg className="w-5 h-5 mx-auto text-gray-300" fill="none" stroke="currentColor" viewBox="0 0 24 24">
      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M18 12H6" />
    </svg>
  );
}
