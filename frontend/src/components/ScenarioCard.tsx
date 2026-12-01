'use client';

import React, { useEffect, useRef, useState } from 'react';
import api from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';
import { formatAmount } from '@/lib/format';
import type { Scenario } from '@/types';
import { ErrorBlock, Spinner } from '@/components/PageState';

type Defaults = NonNullable<Scenario['defaults']>;
type Name = keyof Defaults;

const FIELDS: { name: Name; label: string; help: string }[] = [
  {
    name: 'discount_rate',
    label: 'Discount rate',
    help: 'The yearly return you want. A higher rate gives a lower value.',
  },
  {
    name: 'growth',
    label: 'Growth',
    help: 'How fast cash flow grows at first. It moves towards long-term growth over 5 years.',
  },
  {
    name: 'terminal_growth',
    label: 'Long-term growth',
    help: 'Growth every year after that, for ever.',
  },
  {
    name: 'margin',
    label: 'Cash flow margin',
    help: 'The share of the newest revenue that is left as cash.',
  },
];

const toPercent = (value: number) => String(Number((value * 100).toFixed(2)));

function toInputs(defaults: Defaults): Record<Name, string> {
  return {
    discount_rate: toPercent(defaults.discount_rate),
    growth: toPercent(defaults.growth),
    terminal_growth: toPercent(defaults.terminal_growth),
    margin: toPercent(defaults.margin),
  };
}

/**
 * The DCF with the user's own assumptions.
 *
 * Closed at first and worked out on request, not as someone types: a user may
 * make 30 requests a minute, and the whole site shares them.
 */
export default function ScenarioCard({
  ticker,
  currency,
  price,
}: {
  ticker: string;
  currency?: string | null;
  /** The user's own price, only when it can be compared. It is not sent. */
  price?: number | null;
}) {
  const [isOpen, setIsOpen] = useState(false);
  const [result, setResult] = useState<Scenario | null>(null);
  const [inputs, setInputs] = useState<Record<Name, string> | null>(null);
  // What the result was worked out from. The boxes can change meanwhile.
  const [used, setUsed] = useState<Record<Name, string> | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');
  // Only the newest answer may be shown, and none after leaving the page.
  const latest = useRef(0);

  useEffect(
    () => () => {
      latest.current += 1;
    },
    []
  );

  const calculate = async (chosen: Record<Name, string> | null) => {
    const request = ++latest.current;
    setIsLoading(true);
    setError('');
    const defaults = result?.defaults;
    const params: Partial<Record<Name, number>> = {};
    if (chosen && defaults) {
      const usual = toInputs(defaults);
      for (const { name } of FIELDS) {
        // The box shows a rounded figure. Sending it back unchanged would
        // give a slightly different value from the usual one.
        if (chosen[name] !== usual[name]) params[name] = Number(chosen[name]) / 100;
      }
    }
    try {
      const { data } = await api.get<Scenario>(
        `/ratings/${encodeURIComponent(ticker)}/scenario`,
        { params }
      );
      if (request !== latest.current) return;
      const usual = data.defaults ? toInputs(data.defaults) : null;
      setResult(data);
      setUsed(chosen ?? usual);
      if (!chosen) setInputs(usual);
    } catch (err) {
      if (request === latest.current) {
        setError(getErrorMessage(err, 'The value could not be worked out.'));
      }
    } finally {
      if (request === latest.current) setIsLoading(false);
    }
  };

  const toggle = () => {
    if (!isOpen && !result && !isLoading) calculate(null);
    setIsOpen(!isOpen);
  };

  const warnings = result?.warnings ?? [];
  const value = result?.value;
  const isOld = !!inputs && !!used && FIELDS.some(({ name }) => inputs[name] !== used[name]);

  return (
    <section className="glass-card p-6 space-y-4">
      <h2>
        <button
          type="button"
          onClick={toggle}
          aria-expanded={isOpen}
          className="w-full flex justify-between items-center gap-4 text-left text-lg font-semibold hover:text-blue-300 transition"
        >
          Try your own assumptions
          <span aria-hidden="true">{isOpen ? '−' : '+'}</span>
        </button>
      </h2>

      {isOpen && (
        <div className="space-y-4">
          {inputs && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                calculate(inputs);
              }}
              className="space-y-4"
            >
              <div className="grid sm:grid-cols-2 gap-4">
                {FIELDS.map(({ name, label, help }) => (
                  <div key={name}>
                    <label htmlFor={`scenario-${name}`} className="text-sm text-gray-300">
                      {label} (%)
                    </label>
                    <input
                      id={`scenario-${name}`}
                      type="number"
                      step="any"
                      required
                      aria-describedby={`scenario-${name}-help`}
                      value={inputs[name]}
                      onChange={(e) => setInputs({ ...inputs, [name]: e.target.value })}
                      className="input-field mt-1 text-white"
                    />
                    <p id={`scenario-${name}-help`} className="text-xs text-gray-400 mt-1">
                      {help}
                    </p>
                  </div>
                ))}
              </div>
              <div className="flex flex-wrap gap-3">
                <button
                  type="submit"
                  disabled={isLoading}
                  className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white font-medium px-5 py-3 rounded-xl transition"
                >
                  {isLoading ? 'Calculating…' : 'Calculate'}
                </button>
                <button
                  type="button"
                  disabled={isLoading}
                  onClick={() => calculate(null)}
                  className="border border-white/10 hover:bg-white/5 disabled:opacity-50 text-gray-200 px-5 py-3 rounded-xl transition"
                >
                  Reset
                </button>
              </div>
            </form>
          )}

          {isLoading && !result && <Spinner />}
          {error && (
            <ErrorBlock message={error} onRetry={result ? undefined : () => calculate(null)} />
          )}

          {result && !error && (
            <div aria-live="polite" className={isOld ? 'opacity-50' : ''}>
              {isOld && <p className="text-sm text-gray-300">Press Calculate to update this.</p>}
              {value != null ? (
                <p className="text-2xl font-bold">
                  {formatAmount(value, currency)}{' '}
                  <span className="text-sm font-normal text-gray-400">per ordinary share</span>
                </p>
              ) : (
                <p className="text-gray-300">{result.reason}</p>
              )}
              {value != null && price != null && (
                <p className="text-sm text-gray-300 mt-1">
                  {price === value
                    ? 'Your price is the same as this value.'
                    : `Your price is ${price < value ? 'below' : 'above'} this value.`}
                </p>
              )}
              {warnings.length > 0 && (
                <ul className="list-disc pl-5 mt-2 text-sm text-amber-200/90 space-y-1">
                  {warnings.map((warning) => (
                    <li key={warning}>{warning}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          <p className="text-sm text-gray-400">
            This is not saved and does not change your call. Small changes can make a big
            difference, so a value here is only as good as its assumptions.
          </p>
        </div>
      )}
    </section>
  );
}
