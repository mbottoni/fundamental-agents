'use client';

import React, { useCallback, useEffect, useRef, useState } from 'react';
import Link from 'next/link';
import type { AxiosResponse } from 'axios';
import api from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';
import { formatAmount } from '@/lib/format';
import type { Holding, Portfolio } from '@/types';
import HoldingForm from '@/components/HoldingForm';
import { PanelState } from '@/components/PageState';

const usd = (value: number) => formatAmount(value, 'USD');
const percent = (value: number) => `${(value * 100).toFixed(1)}%`;

/** With a sign and a word, so that it does not rely on colour. */
function Gain({ gain, fraction }: { gain: number; fraction?: number | null }) {
  const word = gain > 0 ? 'Gain' : gain < 0 ? 'Loss' : 'No change';
  const colour = gain > 0 ? 'text-emerald-400' : gain < 0 ? 'text-red-400' : 'text-gray-200';
  return (
    <span className={colour}>
      {word}
      {gain !== 0 && `: ${usd(Math.abs(gain))}`}
      {gain !== 0 && fraction != null && ` (${percent(Math.abs(fraction))})`}
    </span>
  );
}

function Detail({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div>
      <dt className="text-xs text-gray-400">{label}</dt>
      <dd className="mt-0.5">{children}</dd>
    </div>
  );
}

function Summary({ summary }: { summary: Portfolio['summary'] }) {
  const { counted, left_out: leftOut, value, cost, gain } = summary;
  return (
    <section className="glass-card-strong p-6 space-y-3">
      <h2 className="text-lg font-semibold">Total</h2>
      {value != null && cost != null && gain != null ? (
        <dl className="grid sm:grid-cols-3 gap-4 text-lg font-semibold">
          <Detail label="Value">{usd(value)}</Detail>
          <Detail label="Cost">{usd(cost)}</Detail>
          <Detail label="Result so far">
            <Gain gain={gain} fraction={summary.gain_fraction} />
          </Detail>
        </dl>
      ) : (
        <p className="text-gray-300">
          Add a price from the last 30 days to at least one holding to see a total.
        </p>
      )}
      {leftOut > 0 && counted > 0 && (
        <p className="text-sm text-amber-200/90">
          {leftOut === 1 ? '1 holding is' : `${leftOut} holdings are`} left out, because{' '}
          {leftOut === 1 ? 'it has' : 'they have'} no price from the last 30 days.
        </p>
      )}
      <p className="text-sm text-gray-400">
        This uses your prices, which can be from different days. It does not include dividends,
        fees, taxes or shares you have sold.
      </p>
    </section>
  );
}

function HoldingDetails({ holding }: { holding: Holding }) {
  return (
    <>
      <dl className="grid grid-cols-2 md:grid-cols-3 gap-4 text-sm">
        <Detail label="Shares">
          {holding.quantity.toLocaleString(undefined, { maximumFractionDigits: 8 })}
        </Detail>
        <Detail label="Average cost">{usd(holding.cost_per_share)}</Detail>
        <Detail label="Price">
          {holding.price != null ? (
            <>
              {usd(holding.price)}{' '}
              <span className={holding.is_current ? 'text-gray-400' : 'text-amber-200/90'}>
                on {holding.priced_on}
                {!holding.is_current && ' (too old to count)'}
              </span>
            </>
          ) : (
            'None'
          )}
        </Detail>
        {holding.value != null && <Detail label="Value">{usd(holding.value)}</Detail>}
        {holding.gain != null && (
          <Detail label="Result so far">
            <Gain gain={holding.gain} fraction={holding.gain_fraction} />
          </Detail>
        )}
        {holding.weight != null && (
          <Detail label="Share of the total">{percent(holding.weight)}</Detail>
        )}
        {holding.call && (
          <Detail label="Last saved call">
            <span className="capitalize">{holding.call}</span>{' '}
            <span className="text-gray-400">at your price on {holding.call_on}</span>
          </Detail>
        )}
        {holding.opened_on && <Detail label="Bought on">{holding.opened_on}</Detail>}
      </dl>
      {holding.notes && (
        <p className="text-sm text-gray-300 whitespace-pre-wrap break-words">{holding.notes}</p>
      )}
    </>
  );
}

export default function PortfolioContent() {
  const [data, setData] = useState<Portfolio | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  // The holding being edited, or 'new' for the one being added.
  const [editing, setEditing] = useState<number | 'new' | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveError, setSaveError] = useState('');
  const latest = useRef(0);

  const load = useCallback(async () => {
    const request = ++latest.current;
    setLoading(true);
    setError('');
    try {
      const { data: found } = await api.get<Portfolio>('/portfolio/');
      if (request === latest.current) setData(found);
    } catch (err) {
      if (request === latest.current) {
        setError(getErrorMessage(err, 'Your portfolio could not be loaded.'));
      }
    } finally {
      if (request === latest.current) setLoading(false);
    }
  }, []);

  useEffect(() => {
    load();
    return () => {
      latest.current += 1;
    };
  }, [load]);

  /** Every change is answered with the whole portfolio. */
  const change = async (send: () => Promise<AxiosResponse<Portfolio>>) => {
    setSaving(true);
    setSaveError('');
    try {
      const { data: updated } = await send();
      setData(updated);
      setEditing(null);
    } catch (err) {
      setSaveError(getErrorMessage(err, 'The change could not be saved.'));
    } finally {
      setSaving(false);
    }
  };

  const edit = (which: number | 'new' | null) => {
    setEditing(which);
    setSaveError('');
  };

  const remove = (holding: Holding) => {
    if (
      window.confirm(
        `Delete ${holding.ticker} from your portfolio? Prices saved on the Ratings page are kept.`
      )
    ) {
      change(() => api.delete<Portfolio>(`/portfolio/${holding.id}`));
    }
  };

  const failure = saveError && (
    <p role="alert" className="text-red-300 text-sm">
      {saveError}
    </p>
  );

  return (
    <PanelState loading={loading} error={error} onRetry={load}>
      {data && (
        <div className="space-y-6">
          {data.holdings.length > 0 ? (
            <Summary summary={data.summary} />
          ) : (
            <p className="text-gray-300">You have no holdings yet. Add one to get started.</p>
          )}

          {editing === 'new' ? (
            <section className="glass-card p-6 space-y-4">
              <h2 className="text-lg font-semibold">Add a holding</h2>
              <HoldingForm
                saving={saving}
                onCancel={() => edit(null)}
                onSave={(body) => change(() => api.post<Portfolio>('/portfolio/', body))}
              />
              {failure}
            </section>
          ) : (
            <button
              type="button"
              onClick={() => edit('new')}
              className="bg-blue-600 hover:bg-blue-500 text-white font-medium px-5 py-3 rounded-xl transition"
            >
              Add a holding
            </button>
          )}

          {/* A failed delete has no form to show its message in. */}
          {editing === null && failure}

          {data.holdings.map((holding) => (
            <section key={holding.id} className="glass-card p-6 space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <h2 className="text-lg font-semibold">{holding.ticker}</h2>
                <div className="flex gap-4 text-sm">
                  <Link
                    href={`/rating/${encodeURIComponent(holding.ticker)}`}
                    aria-label={`${holding.ticker} rating`}
                    className="text-blue-400 hover:text-blue-300 transition"
                  >
                    Rating
                  </Link>
                  <button
                    type="button"
                    onClick={() => edit(holding.id)}
                    aria-label={`Edit ${holding.ticker}`}
                    className="text-blue-400 hover:text-blue-300 transition"
                  >
                    Edit
                  </button>
                  <button
                    type="button"
                    onClick={() => remove(holding)}
                    disabled={saving}
                    aria-label={`Delete ${holding.ticker}`}
                    className="text-red-300 hover:text-red-200 disabled:opacity-50 transition"
                  >
                    Delete
                  </button>
                </div>
              </div>
              {editing === holding.id ? (
                <>
                  <HoldingForm
                    holding={holding}
                    saving={saving}
                    onCancel={() => edit(null)}
                    onSave={(body) =>
                      change(() => api.patch<Portfolio>(`/portfolio/${holding.id}`, body))
                    }
                  />
                  {failure}
                </>
              ) : (
                <HoldingDetails holding={holding} />
              )}
            </section>
          ))}
        </div>
      )}
    </PanelState>
  );
}
