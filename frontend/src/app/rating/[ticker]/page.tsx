'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import { useParams } from 'next/navigation';
import api from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';
import { formatAmount } from '@/lib/format';
import type { CompanyRating } from '@/types';
import AppNav from '@/components/AppNav';
import RequireAuth from '@/components/RequireAuth';
import ScenarioCard from '@/components/ScenarioCard';
import TickerForm from '@/components/TickerForm';
import { PanelState } from '@/components/PageState';

const PART_NAMES: Record<string, string> = {
  quality: 'Profitability and quality',
  growth: 'Growth',
  financial_health: 'Financial health',
  pe_ratio: 'P/E',
  fcf_yield: 'Free cash flow yield',
  ev_ebitda: 'EV/EBITDA',
};

const COLOURS: Record<string, string> = {
  strong: 'text-emerald-400',
  cheap: 'text-emerald-400',
  'strong buy': 'text-emerald-400',
  buy: 'text-emerald-400',
  weak: 'text-red-400',
  expensive: 'text-red-400',
  sell: 'text-red-400',
  'strong sell': 'text-red-400',
};

/** Today where the user is. `toISOString` would give the date in UTC. */
function localToday(): string {
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

function RatingCard({
  title,
  rating,
}: {
  title: string;
  rating: CompanyRating['business'] | CompanyRating['price_rating'];
}) {
  const { label, score, reason } = rating;
  const parts = Object.entries(rating.parts ?? {});
  const drivers = rating.drivers ?? [];
  return (
    <section className="glass-card p-6 space-y-4">
      <div className="flex items-baseline justify-between gap-4">
        <h2 className="text-lg font-semibold">{title}</h2>
        {label && (
          <p className={`font-bold capitalize ${COLOURS[label] ?? 'text-gray-200'}`}>
            {label}{' '}
            {score != null && (
              <span className="text-sm font-normal text-gray-400">({score.toFixed(2)})</span>
            )}
          </p>
        )}
      </div>
      {reason && <p className="text-gray-300">{reason}</p>}
      {parts.length > 0 && (
        <dl className="space-y-1 text-sm">
          {parts.map(([name, value]) => (
            <div key={name} className="flex justify-between gap-4">
              <dt className="text-gray-400">{PART_NAMES[name] ?? name}</dt>
              <dd>{value == null ? 'Not available' : value.toFixed(2)}</dd>
            </div>
          ))}
        </dl>
      )}
      {drivers.length > 0 && <p className="text-sm text-gray-400">Based on: {drivers.join(', ')}.</p>}
    </section>
  );
}

const POSITIONS = {
  below: 'Your price is below this range.',
  within: 'Your price is within this range.',
  above: 'Your price is above this range.',
};

function EstimatedValueCard({ data }: { data: CompanyRating }) {
  const { low, central, high, reason } = data.estimated_value;
  const warnings = data.estimated_value.warnings ?? [];
  const amount = (value: number) => formatAmount(value, data.currency);

  return (
    <section className="glass-card p-6 space-y-3">
      <h2 className="text-lg font-semibold">Estimated value</h2>
      {low != null && central != null && high != null ? (
        <>
          <p className="text-2xl font-bold">
            {amount(low)} to {amount(high)}
          </p>
          <p className="text-sm text-gray-400">
            Per ordinary share, from a discounted cash flow (DCF) at discount rates of 10% to 8%. At
            9% it is {amount(central)}.
          </p>
          {data.price_position && (
            <p className="text-sm text-gray-300">{POSITIONS[data.price_position]}</p>
          )}
          {warnings.length > 0 && (
            <ul className="list-disc pl-5 text-sm text-amber-200/90 space-y-1">
              {warnings.map((warning) => (
                <li key={warning}>{warning}</li>
              ))}
            </ul>
          )}
        </>
      ) : (
        <p className="text-gray-300">{reason}</p>
      )}
      <p className="text-sm text-gray-500">
        This does not count towards the call. It depends heavily on its assumptions, and nothing
        shows that it is accurate.
      </p>
    </section>
  );
}

function RatingContent({ ticker }: { ticker: string }) {
  const [data, setData] = useState<CompanyRating | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [price, setPrice] = useState('');
  const [pricedOn, setPricedOn] = useState(localToday);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  // Only the newest load may be shown, if several are running.
  const latest = useRef(0);

  const path = `/ratings/${encodeURIComponent(ticker)}`;

  const load = useCallback(async () => {
    const request = ++latest.current;
    setLoading(true);
    setError('');
    try {
      const { data: found } = await api.get<CompanyRating>(path);
      if (request === latest.current) setData(found);
    } catch (err) {
      if (request === latest.current) {
        setError(getErrorMessage(err, 'The rating could not be loaded.'));
      }
    } finally {
      if (request === latest.current) setLoading(false);
    }
  }, [path]);

  useEffect(() => {
    load();
    return () => {
      latest.current += 1;
    };
  }, [load]);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setSaveError('');
    try {
      const { data: saved } = await api.put<CompanyRating>(`${path}/price`, {
        price: Number(price),
        priced_on: pricedOn,
      });
      setData(saved);
      setPrice('');
    } catch (err) {
      setSaveError(getErrorMessage(err, 'The price could not be saved.'));
    } finally {
      setSaving(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(`Delete every price you saved for ${ticker}, and the calls they gave?`)) {
      return;
    }
    setSaving(true);
    setSaveError('');
    try {
      await api.delete(`${path}/price`);
      await load();
    } catch (err) {
      setSaveError(getErrorMessage(err, 'The prices could not be deleted.'));
    } finally {
      setSaving(false);
    }
  };

  const entered = data?.entered;
  // Nothing can be rated, so both ratings give the same reason.
  const unrated = !!data?.business.reason && data.business.reason === data.price_rating.reason;

  return (
    <PanelState loading={loading} error={error} onRetry={load}>
      {data && (
        <div className="space-y-6">
          <p className="text-sm text-gray-400">
            Source: {data.source}
            {data.year_end && (
              <>
                , {data.form ?? 'annual report'} for the year ended {data.year_end}
                {data.currency && `, in ${data.currency}`}. These are annual figures, so they can be
                many months old
              </>
            )}
            .
          </p>

          {data.call && entered && (
            <section className="glass-card-strong p-6">
              <p className="text-sm text-gray-400">Your call</p>
              <p className={`text-3xl font-bold capitalize ${COLOURS[data.call] ?? 'text-gray-200'}`}>
                {data.call}
              </p>
              <p className="text-sm text-gray-400 mt-1">
                At ${entered.price.toLocaleString()} on {entered.priced_on}, using the latest figures.
              </p>
            </section>
          )}

          {unrated ? (
            <RatingCard title="No rating" rating={data.business} />
          ) : (
            <>
              <div className="grid md:grid-cols-2 gap-6">
                <RatingCard title="Business" rating={data.business} />
                <RatingCard title="Price" rating={data.price_rating} />
              </div>
              <p className="text-sm text-gray-500">Scores go from -1 (worst) to 1 (best).</p>
              <EstimatedValueCard data={data} />
              <ScenarioCard
                ticker={ticker}
                currency={data.currency}
                price={data.price_rating.label ? entered?.price : null}
              />
            </>
          )}

          {(data.accepts_price || entered) && (
            <section className="glass-card p-6 space-y-4">
              <div>
                <h2 className="text-lg font-semibold">Your share price</h2>
                <p className="text-sm text-gray-400 mt-1">
                  Other users cannot see your price or call, and they are never added to reports.
                </p>
              </div>

              {entered && (
                <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-gray-300">
                  <p>
                    Saved: ${entered.price.toLocaleString()} on {entered.priced_on}.{' '}
                    {entered.call ? `Call when saved: ${entered.call}` : 'No call when saved'}, using
                    the year ended {entered.year_end}.
                  </p>
                  <button
                    type="button"
                    onClick={remove}
                    disabled={saving}
                    className="text-red-300 hover:text-red-200 disabled:opacity-50 transition"
                  >
                    Delete my prices
                  </button>
                </div>
              )}

              {data.accepts_price && (
                <form onSubmit={save} className="grid sm:grid-cols-[1fr_1fr_auto] gap-3 items-end">
                  <label className="text-sm text-gray-400">
                    Price per share, in US dollars
                    <input
                      type="number"
                      inputMode="decimal"
                      step="any"
                      min="0.0001"
                      max="10000000"
                      required
                      value={price}
                      onChange={(e) => setPrice(e.target.value)}
                      className="input-field mt-1 text-white"
                    />
                  </label>
                  <label className="text-sm text-gray-400">
                    Date of the price (last 30 days)
                    <input
                      type="date"
                      required
                      max={localToday()}
                      value={pricedOn}
                      onChange={(e) => setPricedOn(e.target.value)}
                      className="input-field mt-1 text-white [color-scheme:dark]"
                    />
                  </label>
                  <button
                    type="submit"
                    disabled={saving}
                    className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white font-medium px-5 py-3 rounded-xl transition"
                  >
                    {saving ? 'Saving…' : 'Save'}
                  </button>
                </form>
              )}
            </section>
          )}

          {saveError && (
            <p role="alert" className="text-red-300 text-sm">
              {saveError}
            </p>
          )}
        </div>
      )}
    </PanelState>
  );
}

function RatingPageContent() {
  const params = useParams();
  // Next.js leaves the parameter encoded.
  let ticker = params.ticker as string;
  try {
    ticker = decodeURIComponent(ticker);
  } catch {
    // Not valid encoding, so not a ticker either: the API will say so.
  }
  ticker = ticker.toUpperCase();

  return (
    <div className="bg-gray-950 text-white min-h-screen">
      <AppNav />
      <main className="max-w-4xl mx-auto px-6 py-8 space-y-6">
        <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
          <h1 className="text-3xl font-bold">{ticker} rating</h1>
          <TickerForm />
        </div>
        <p className="text-sm text-amber-200/90 bg-amber-500/10 border border-amber-500/20 rounded-xl px-4 py-3">
          This is the new score, and it has not been tested against later returns. Reports still use
          the old score, so their calls can be different. This is not financial advice.
        </p>
        {/* The key clears one company's price form before showing the next. */}
        <RatingContent key={ticker} ticker={ticker} />
      </main>
    </div>
  );
}

export default function RatingPage() {
  return (
    <RequireAuth>
      <RatingPageContent />
    </RequireAuth>
  );
}
