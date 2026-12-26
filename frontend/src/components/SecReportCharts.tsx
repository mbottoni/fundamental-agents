'use client';

import React from 'react';
import type { ChartData, SecReportData, YearFigures } from '@/types';
import ChartSection from './charts/ChartSection';
import ChartTable from './charts/ChartTable';
import MarginLines from './charts/MarginLines';
import MetricBars from './charts/MetricBars';
import YearBars from './charts/YearBars';
import { BAR_FILL } from './charts/chartTheme';
import { fmtAmount } from './charts/format';

const FIGURES: { field: Exclude<keyof YearFigures, 'year_end'>; title: string }[] = [
  { field: 'revenue', title: 'Revenue' },
  { field: 'operating_income', title: 'Operating income' },
  { field: 'net_income', title: 'Net income' },
  { field: 'free_cash_flow', title: 'Free cash flow' },
];

/**
 * The charts of a report from SEC filings.
 *
 * It has no price and no call: reports are copied between users, and those are
 * private. The rating and the estimated value are in the report's text.
 */
export default function SecReportCharts({ data, sec }: { data: ChartData; sec: SecReportData }) {
  return (
    <div className="space-y-6 mt-8">
      <h2 className="text-2xl font-bold bg-gradient-to-r from-blue-400 to-cyan-400 bg-clip-text text-transparent">
        Charts
      </h2>

      <ChartSection
        title="Past years"
        subtitle={
          `From ${sec.source}${sec.currency ? `, in ${sec.currency}` : ''}. ` +
          'Each chart has its own scale.'
        }
        id="viz-years"
      >
        <div className="grid md:grid-cols-2 gap-x-8 gap-y-8">
          {FIGURES.map(({ field, title }) => (
            <YearBars
              key={field}
              title={title}
              field={field}
              years={sec.years}
              currency={sec.currency}
            />
          ))}
        </div>
        <ChartTable
          title="Past years"
          columns={['Year ended', ...FIGURES.map(({ title }) => title)]}
          rows={[...sec.years]
            .reverse()
            .map((year) => [
              year.year_end,
              ...FIGURES.map(({ field }) => fmtAmount(year[field], sec.currency)),
            ])}
        />
      </ChartSection>

      <ChartSection
        title="Margins"
        subtitle="Each as a share of that year's revenue. A year without the figures is a gap."
        id="viz-margins"
      >
        <MarginLines years={sec.years} />
      </ChartSection>

      <div className="grid lg:grid-cols-2 gap-6">
        <ChartSection
          title="Profitability"
          subtitle={`Year ended ${sec.year_end}`}
          id="viz-profitability"
        >
          <MetricBars
            title="Profitability"
            data={data.profitability}
            color={BAR_FILL}
            labelWidth={130}
            unit="%"
            showMissing
          />
        </ChartSection>
        <ChartSection title="Growth" subtitle={`Up to ${sec.year_end}`} id="viz-growth">
          <MetricBars
            title="Growth"
            data={data.growth}
            color={BAR_FILL}
            labelWidth={130}
            unit="%"
            showMissing
          />
          <p className="text-xs text-gray-400 mt-3">
            There is no growth rate from a loss or zero. A rate over three years also needs the
            newest year to be above zero.
          </p>
        </ChartSection>
      </div>
    </div>
  );
}
