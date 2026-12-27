'use client';

/**
 * What every way of showing a report shares: loading it, its text and its
 * charts. Only the frame around them differs, so the two cannot disagree.
 */
import dynamic from 'next/dynamic';
import Link from 'next/link';
import React, { useEffect, useMemo } from 'react';
import ReactMarkdown, { type Components } from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { useApi } from '@/hooks/useApi';
import { METHOD, NOT_ADVICE } from '@/lib/legalText';
import type { ChartData, Report } from '@/types';
import { ErrorBlock, LoadingBlock } from '@/components/PageState';

/**
 * Recharts is most of a report's JavaScript, and the text comes first.
 *
 * They load as soon as the page opens, not on scrolling to them: a printed
 * report would have none. That first try is in `useReport`, because this one
 * waits for the report, and it is tried again here if it failed. If they cannot
 * be loaded, the text must stay. A deploy replaces these files, so it can
 * happen to a page already open.
 */
const loadCharts = () => import('@/components/ReportCharts');

export const ReportCharts = dynamic(
  () => loadCharts().catch(() => ({ default: ChartsUnavailable })),
  { ssr: false, loading: () => <LoadingBlock label="Loading the charts…" /> }
);

function ChartsUnavailable() {
  return (
    <div className="mt-8 print:hidden">
      <ErrorBlock
        message="The charts could not be loaded. The rest of the report is complete."
        retryLabel="Reload the page"
        onRetry={() => window.location.reload()}
      />
    </div>
  );
}

export const sectionId = (title: string) =>
  title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');

export function useReport(reportId: string) {
  useEffect(() => {
    loadCharts().catch(() => {});
  }, []);

  // A finished report never changes.
  const { data: report, error, loading, reload } = useApi<Report>(
    `/reports/${encodeURIComponent(reportId)}`,
    { failure: 'The report could not be loaded.', fixed: true }
  );

  const chartData: ChartData | null =
    typeof report?.chart_data === 'string'
      ? JSON.parse(report.chart_data)
      : report?.chart_data ?? null;

  // Its sections, for a table of contents.
  const sections = useMemo(() => {
    if (!report?.content) return [];
    return Array.from(report.content.matchAll(/^## (.+)$/gm), (match) => {
      const title = match[1].trim();
      return { id: sectionId(title), title };
    });
  }, [report?.content]);

  return { report, chartData, sections, error, loading, reload };
}

/** The report's text. `after` adds something below a section's heading. */
export function ReportText({
  content,
  after,
}: {
  content?: string | null;
  after?: (title: string) => React.ReactNode;
}) {
  const components: Components = {
    // Scrolls by itself on a narrow screen, not the whole page.
    table: ({ node: _node, ...props }) => (
      <div className="overflow-x-auto">
        <table {...props} />
      </div>
    ),
    h2: ({ node: _node, children, ...props }) => {
      const text = typeof children === 'string' ? children : String(children);
      return (
        <>
          <h2 id={sectionId(text)} {...props}>
            {children}
          </h2>
          {after?.(text)}
        </>
      );
    },
  };
  return (
    // Tables are not part of basic Markdown: without remark-gfm the report's
    // show as rows of pipes. A single ~ stays a ~, rather than striking text out.
    <ReactMarkdown remarkPlugins={[[remarkGfm, { singleTilde: false }]]} components={components}>
      {content}
    </ReactMarkdown>
  );
}

/** Above every report's text, in both interfaces (#46). */
export function ReportNotice() {
  return (
    <p>
      <em>{NOT_ADVICE}</em> <Link href={METHOD.path}>{METHOD.title}</Link>.
    </p>
  );
}
