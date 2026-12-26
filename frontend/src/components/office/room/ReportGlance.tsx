'use client';

import React from 'react';
import { fmtAmount } from '@/components/charts/format';
import type { SecReportData, YearFigures } from '@/types';
import { Message } from '../kit';

/**
 * The main figures of a new report at a glance, from its own chart data, so
 * they cannot differ from its text. Older reports have none of this.
 */
export default function ReportGlance({ sec }: { sec: SecReportData }) {
  const { business, estimated_value: value, currency } = sec;
  const newest = sec.years[sec.years.length - 1];
  const before = sec.years[sec.years.length - 2];
  return (
    <>
      <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Tile title="Business rating" accent="border-t-[#23635f]">
          {business.label ? (
            <>
              <Big className={RATING_COLOR[business.label]}>
                {business.label[0].toUpperCase() + business.label.slice(1)}
              </Big>
              {business.score != null && (
                <Meter score={business.score} fill={RATING_FILL[business.label]} />
              )}
            </>
          ) : (
            <>
              <Big>Not rated</Big>
              <Small>{business.reason}</Small>
            </>
          )}
        </Tile>
        <Tile title="Estimated value per share" accent="border-t-[#2a4d8f]">
          {value.reason == null && value.low != null && value.high != null ? (
            <>
              <Big>
                {fmtAmount(value.low, currency)} to {fmtAmount(value.high, currency)}
              </Big>
              <Small>
                {value.central != null && `Middle estimate ${fmtAmount(value.central, currency)}. `}
                From a DCF. It counts towards no call.
              </Small>
            </>
          ) : (
            <>
              <Big>No estimate</Big>
              <Small>{value.reason}</Small>
            </>
          )}
        </Tile>
        <Figure
          title="Revenue"
          field="revenue"
          accent="border-t-[#d98a4e]"
          newest={newest}
          before={before}
          currency={currency}
        />
        <Figure
          title="Free cash flow"
          field="free_cash_flow"
          accent="border-t-[#8a3f45]"
          newest={newest}
          before={before}
          currency={currency}
        />
      </ul>
      <Checks found={sec.checks} />
    </>
  );
}

/** Worth Checking's findings. Reports made before it have none to show. */
function Checks({ found }: { found?: string[] | null }) {
  if (!found) return null;
  return (
    <div className="mt-4">
      {found.length === 0 ? (
        <Message>
          Nothing that the report&rsquo;s checks look for was found.{' '}
          <a href="#worth-checking" className="underline">What was checked</a>
        </Message>
      ) : (
        <Message kind="warning">
          {found.length === 1 ? 'One thing' : `${found.length} things`} worth checking, which are
          facts, not a verdict.
          <ul className="mt-2 list-disc pl-5">
            {found.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <a href="#worth-checking" className="mt-2 inline-block underline">
            What was checked
          </a>
        </Message>
      )}
    </div>
  );
}

/** The word says it too: the colour only adds to it. */
const RATING_COLOR: Record<string, string> = {
  strong: 'text-[#1f6336]',
  average: 'text-[#8a4b00]',
  weak: 'text-[#a3261f]',
};
const RATING_FILL: Record<string, string> = {
  strong: 'bg-[#1f6336]',
  average: 'bg-[#c27a1a]',
  weak: 'bg-[#a3261f]',
};

function Tile({
  title,
  accent,
  children,
}: {
  title: string;
  accent: string;
  children: React.ReactNode;
}) {
  return (
    <li className={`border-2 border-t-8 border-[#d8bd90] bg-white p-4 shadow-[4px_4px_0_#d8bd90] ${accent}`}>
      <h3 className="mb-1 text-xs font-semibold uppercase tracking-wide text-[#66495a]">{title}</h3>
      {children}
    </li>
  );
}

const Big = ({ children, className = '' }: { children: React.ReactNode; className?: string }) => (
  <p className={`text-xl font-bold tabular-nums ${className}`}>{children}</p>
);
const Small = ({ children }: { children: React.ReactNode }) => (
  <p className="mt-1 text-sm text-[#66495a]">{children}</p>
);

/** Where the score is, from -1 to 1. The number is in words too. */
function Meter({ score, fill = 'bg-[#23635f]' }: { score: number; fill?: string }) {
  const at = Math.min(100, Math.max(0, ((score + 1) / 2) * 100));
  return (
    <>
      <div className="relative mt-2 h-3 border border-[#b89a6c] bg-[#f3dfb8]" aria-hidden="true">
        <div className={`absolute inset-y-0 left-0 ${fill}`} style={{ width: `${at}%` }} />
      </div>
      <Small>Score {score.toFixed(2)}, from -1 (worst) to 1 (best).</Small>
    </>
  );
}

/** The newest figure, and its change from the year before when that means something. */
function Figure({
  title,
  field,
  accent,
  newest,
  before,
  currency,
}: {
  title: string;
  field: 'revenue' | 'free_cash_flow';
  accent: string;
  newest?: YearFigures;
  before?: YearFigures;
  currency: string | null;
}) {
  const now = newest?.[field];
  const then = before?.[field];
  // There is no rate from a loss or zero.
  const change = now != null && then != null && then > 0 ? now / then - 1 : null;
  return (
    <Tile title={title} accent={accent}>
      <Big>{fmtAmount(now, currency)}</Big>
      <Small>
        {newest && `Year ended ${newest.year_end}. `}
        {change != null && (
          <span className={`font-semibold ${change >= 0 ? 'text-[#1f6336]' : 'text-[#a3261f]'}`}>
            {/* A drawn arrow, not a character, so that it adds no words. */}
            <span
              aria-hidden="true"
              className={`mr-1 inline-block border-x-[5px] border-x-transparent align-middle ${
                change >= 0 ? 'border-b-[8px] border-b-current' : 'border-t-[8px] border-t-current'
              }`}
            />
            {`${change >= 0 ? 'Up' : 'Down'} ${Math.abs(change * 100).toFixed(1)}% from the year before.`}
          </span>
        )}
      </Small>
    </Tile>
  );
}
