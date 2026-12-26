'use client';

import Link from 'next/link';
import React from 'react';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import { ReportCharts, ReportText, useReport } from '@/components/report/shared';
import { PEOPLE, type PersonId } from '../art/people';
import PixelText from '../art/PixelText';
import { Button, Kit, Message, Panel, PanelState } from '../kit';
import ReportGlance from './ReportGlance';

/**
 * Who made each section of a new report, from the step that really made it
 * (#148). Older reports were made by other code, so they have none.
 */
const MADE_BY: Record<string, PersonId> = {
  Summary: 'writer',
  'Worth Checking': 'numbers',
  'Business Rating': 'business',
  'Estimated Value': 'value',
  'Past Years': 'numbers',
  Margins: 'numbers',
  'What Changed': 'numbers',
  Profitability: 'numbers',
  Growth: 'numbers',
  'Financial Health': 'numbers',
  'About This Report': 'writer',
};

const PROSE =
  'prose max-w-none text-[#2b1b2e] prose-headings:text-[#2b1b2e] prose-a:text-[#2a4d8f] prose-strong:text-[#2b1b2e] prose-h2:mt-10 prose-h2:border-b-2 prose-h2:border-[#d8bd90] prose-h2:pb-2 prose-th:text-[#2b1b2e] prose-td:text-[#2b1b2e] prose-table:w-auto prose-table:min-w-[min(100%,36rem)] [&_td]:tabular-nums [&_td:not(:first-child)]:text-right [&_th:not(:first-child)]:text-right';

/** A report in the office, in a retro frame. Printing leaves the office out. */
export default function OfficeReport({ reportId }: { reportId: string }) {
  const { report, chartData, sections, error, loading, reload } = useReport(reportId);
  const isNew = !!chartData?.sec;
  // Its title and source come first, then the main figures and the charts.
  const content = report?.content ?? '';
  const cut = content.indexOf('\n## ');
  const head = cut === -1 ? content : content.slice(0, cut);
  const rest = cut === -1 ? '' : content.slice(cut);
  const byWhom = (title: string) =>
    isNew && MADE_BY[title] ? (
      <p className="!-mt-2 text-sm text-[#66495a]">By the {PEOPLE[MADE_BY[title]].toLowerCase()}</p>
    ) : null;
  // A report has its own title, which names the page: only one may be its heading.
  const Title = report ? 'p' : 'h1';

  return (
    <Kit>
      <main className="mx-auto max-w-6xl px-4 py-6 print:max-w-none print:p-0">
        <nav className="mb-6 flex flex-wrap items-center justify-between gap-4 print:hidden">
          <Link href="/office" className="font-semibold underline underline-offset-4">
            Back to the office
          </Link>
          <div className="flex flex-wrap items-center gap-6">
            <InterfaceSwitch to="classic" className="underline underline-offset-4" />
            {report && <Button onClick={() => window.print()}>Print</Button>}
          </div>
        </nav>
        <Panel className="!p-0 print:!shadow-none">
          <div className="flex items-center justify-between gap-3 bg-[#8a3f45] px-4 py-3 text-white print:hidden">
            <Title>
              <PixelText text="Report" size={2} />
            </Title>
            {report && (
              <span className="text-sm">
                Made {new Date(report.created_at).toLocaleDateString()}
              </span>
            )}
          </div>
          <div className="px-5 py-6 sm:px-8">
            <PanelState loading={loading} error={error} onRetry={reload}>
              <article>
                <div className={`${PROSE} mb-6`}>
                  <ReportText content={head} />
                </div>
                {isNew && chartData?.sec && (
                  <section aria-label="At a glance" className="mb-6">
                    <ReportGlance sec={chartData.sec} />
                  </section>
                )}
                {sections.length > 0 && (
                  <nav aria-label="In this report" className="mb-8 print:hidden">
                    <ul className="flex flex-wrap gap-x-5 gap-y-2 text-sm">
                      {sections.map(({ id, title }) => (
                        <li key={id}>
                          <a href={`#${id}`} className="text-[#2a4d8f] underline underline-offset-4">
                            {title}
                          </a>
                        </li>
                      ))}
                      {chartData && (
                        <li>
                          <a href="#charts" className="text-[#2a4d8f] underline underline-offset-4">
                            Charts
                          </a>
                        </li>
                      )}
                    </ul>
                  </nav>
                )}
                {report && !isNew && (
                  <div className="mb-6">
                    <Message kind="warning">
                      This is an older report, made before reports came only from companies&rsquo;
                      filings with the SEC. It may include market prices and a call to buy, hold
                      or sell, which newer reports do not.
                    </Message>
                  </div>
                )}
                {/* The charts are drawn for a dark page, so they get one: a screen. */}
                {chartData && (
                  <div
                    id="charts"
                    className="-mx-5 mb-8 scroll-mt-4 bg-gray-950 px-3 py-1 text-white sm:mx-0 sm:p-6 print:bg-white print:p-0"
                  >
                    <ReportCharts data={chartData} />
                  </div>
                )}
                <div className={PROSE}>
                  <ReportText content={rest} after={byWhom} />
                </div>
                {report && !isNew && (
                  <p className="mt-8 border-t-2 border-[#d8bd90] pt-4 text-sm">
                    This is not financial advice. The rating has not been tested against later
                    returns.
                  </p>
                )}
              </article>
            </PanelState>
          </div>
        </Panel>
      </main>
    </Kit>
  );
}
