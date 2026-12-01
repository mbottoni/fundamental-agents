'use client';

import React, { useEffect, useState, useCallback } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import api from '@/lib/api';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { Report, ChartData } from '@/types';
import AppNav from '@/components/AppNav';
import RequireAuth from '@/components/RequireAuth';
import ChartSection from '@/components/charts/ChartSection';
import DCFComparison from '@/components/charts/DCFComparison';
import DividendChart from '@/components/charts/DividendChart';
import MetricBars from '@/components/charts/MetricBars';
import PeerComparison from '@/components/charts/PeerComparison';
import PriceChart from '@/components/charts/PriceChart';
import RecommendationScorecard from '@/components/charts/RecommendationScorecard';
import RevenueDonut from '@/components/charts/RevenueDonut';
import RiskBadge from '@/components/charts/RiskBadge';
import RSIGauge from '@/components/charts/RSIGauge';
import SentimentDonut from '@/components/charts/SentimentDonut';
import Stat from '@/components/charts/Stat';
import TrendSignals from '@/components/charts/TrendSignals';
import { COLORS } from '@/components/charts/chartTheme';
import { fmtCurrency, fmtNum, fmtPct } from '@/components/charts/format';

function ReportPageContent() {
  const [report, setReport] = useState<Report | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [activeSection, setActiveSection] = useState('');
  const params = useParams();
  const reportId = params.id as string;

  useEffect(() => {
    if (!reportId) return;
    (async () => {
      try {
        const res = await api.get<Report>(`/reports/${reportId}`);
        setReport(res.data);
      } catch {
        setError('Failed to fetch report. It may not exist or you may not have access.');
      } finally {
        setLoading(false);
      }
    })();
  }, [reportId]);

  // Extract sections from markdown for the sidebar nav
  const sections = React.useMemo(() => {
    if (!report?.content) return [];
    const headingRegex = /^## (.+)$/gm;
    const found: { id: string; title: string }[] = [];
    let match;
    while ((match = headingRegex.exec(report.content)) !== null) {
      const title = match[1].trim();
      const id = title.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
      found.push({ id, title });
    }
    return found;
  }, [report?.content]);

  // Scroll spy
  useEffect(() => {
    if (sections.length === 0) return;

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            setActiveSection(entry.target.id);
          }
        }
      },
      { rootMargin: '-20% 0px -70% 0px' }
    );

    sections.forEach(({ id }) => {
      const el = document.getElementById(id);
      if (el) observer.observe(el);
    });

    return () => observer.disconnect();
  }, [sections, report]);

  const handlePrint = useCallback(() => {
    window.print();
  }, []);

  if (loading) {
    return (
      <div className="bg-gray-950 text-white min-h-screen flex items-center justify-center">
        <div className="flex flex-col items-center gap-3">
          <div className="animate-spin h-8 w-8 border-2 border-blue-500 border-t-transparent rounded-full" />
          <span className="text-gray-400">Loading report...</span>
        </div>
      </div>
    );
  }

  return (
    <div className="bg-gray-950 text-white min-h-screen">
      {/* ── Top Bar ────────────────────────────────────────── */}
      <nav className="border-b border-gray-800 bg-gray-950/80 backdrop-blur-sm sticky top-0 z-50 print:hidden">
        <div className="max-w-screen-2xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex justify-between items-center h-14">
            <div className="flex items-center gap-4">
              <Link
                href="/dashboard"
                className="text-gray-400 hover:text-white transition flex items-center gap-1.5 text-sm"
              >
                <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15 19l-7-7 7-7" />
                </svg>
                Dashboard
              </Link>
              <span className="text-gray-700">|</span>
              <span className="text-gray-300 font-medium text-sm">Report #{reportId}</span>
            </div>
            <div className="flex items-center gap-3">
              {report && (
                <>
                  <span className="text-gray-400 text-xs">
                    Generated {new Date(report.created_at).toLocaleString()}
                  </span>
                  <button
                    onClick={handlePrint}
                    className="text-gray-400 hover:text-white transition text-sm flex items-center gap-1.5"
                  >
                    <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M6.72 13.829c-.24.03-.48.062-.72.096m.72-.096a42.415 42.415 0 0110.56 0m-10.56 0L6.34 18m10.94-4.171c.24.03.48.062.72.096m-.72-.096L17.66 18m0 0l.229 2.523a1.125 1.125 0 01-1.12 1.227H7.231c-.662 0-1.18-.568-1.12-1.227L6.34 18m11.318 0h1.091A2.25 2.25 0 0021 15.75V9.456c0-1.081-.768-2.015-1.837-2.175a48.055 48.055 0 00-1.913-.247M6.34 18H5.25A2.25 2.25 0 013 15.75V9.456c0-1.081.768-2.015 1.837-2.175a48.041 48.041 0 011.913-.247m10.5 0a48.536 48.536 0 00-10.5 0m10.5 0V3.375c0-.621-.504-1.125-1.125-1.125h-8.25c-.621 0-1.125.504-1.125 1.125v3.659M18.75 9.456l-.22-3.003" />
                    </svg>
                    Print
                  </button>
                </>
              )}
            </div>
          </div>
        </div>
      </nav>

      {/* ── Error ──────────────────────────────────────────── */}
      {error && (
        <div className="max-w-4xl mx-auto px-4 pt-8">
          <div className="bg-red-500/10 border border-red-500/30 text-red-400 p-4 rounded-xl">
            {error}
          </div>
        </div>
      )}

      {/* ── Layout: sidebar + content ──────────────────────── */}
      {report && (
        <div className="max-w-screen-2xl mx-auto flex">
          {/* Sidebar - Table of Contents */}
          <aside className="hidden lg:block w-64 flex-shrink-0 print:hidden">
            <div className="sticky top-20 px-6 py-8">
              <p className="text-xs uppercase tracking-wider text-gray-400 font-semibold mb-4">Table of Contents</p>
              <nav className="space-y-0.5">
                {sections.map(({ id, title }) => (
                  <a
                    key={id}
                    href={`#${id}`}
                    className={`block text-sm py-1.5 px-3 rounded-md transition ${
                      activeSection === id
                        ? 'bg-blue-500/10 text-blue-400 font-medium'
                        : 'text-gray-400 hover:text-gray-300'
                    }`}
                  >
                    {title}
                  </a>
                ))}
              </nav>
            </div>
          </aside>

          {/* Main content */}
          <main className="flex-1 min-w-0 px-4 sm:px-6 lg:px-8 py-8">
            <article className="bg-gray-900 border border-gray-800 rounded-xl p-6 md:p-10 prose prose-invert prose-sm md:prose-base max-w-none
              prose-headings:scroll-mt-20
              prose-h1:text-2xl prose-h1:md:text-3xl prose-h1:font-bold prose-h1:bg-gradient-to-r prose-h1:from-blue-400 prose-h1:to-cyan-400 prose-h1:bg-clip-text prose-h1:text-transparent prose-h1:pb-2
              prose-h2:text-xl prose-h2:md:text-2xl prose-h2:font-semibold prose-h2:text-white prose-h2:border-b prose-h2:border-gray-800 prose-h2:pb-3 prose-h2:mt-10
              prose-h3:text-lg prose-h3:font-medium prose-h3:text-gray-200 prose-h3:mt-6
              prose-strong:text-white
              prose-li:text-gray-300 prose-li:marker:text-gray-600
              prose-p:text-gray-300
              prose-hr:border-gray-800
            ">
              {/* Tables are not part of basic Markdown: without remark-gfm the
                  report's show as rows of pipes. A single ~ stays a ~, rather
                  than striking text out. */}
              <ReactMarkdown
                remarkPlugins={[[remarkGfm, { singleTilde: false }]]}
                components={{
                  // Scrolls by itself on a narrow screen, not the whole page.
                  table: ({ node: _node, ...props }) => (
                    <div className="overflow-x-auto">
                      <table {...props} />
                    </div>
                  ),
                  h2: ({ children, ...props }) => {
                    const text = typeof children === 'string' ? children : String(children);
                    const id = text.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/(^-|-$)/g, '');
                    return <h2 id={id} {...props}>{children}</h2>;
                  },
                }}
              >
                {report.content}
              </ReactMarkdown>
            </article>

            {/* ── Data Visualizations ────────────────────── */}
            {report.chart_data && (() => {
              const cd: ChartData = typeof report.chart_data === 'string'
                ? JSON.parse(report.chart_data)
                : report.chart_data;

              return (
                <div className="space-y-6 mt-8">
                  <h2 className="text-2xl font-bold bg-gradient-to-r from-blue-400 to-cyan-400 bg-clip-text text-transparent">
                    Data Visualizations
                  </h2>

                  {/* Quick Stats */}
                  <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
                    <Stat label="Current Price" value={fmtCurrency(cd.current_price)} />
                    <Stat label="RSI" value={fmtNum(cd.rsi)} color={cd.rsi && cd.rsi > 70 ? 'text-red-400' : cd.rsi && cd.rsi < 30 ? 'text-emerald-400' : 'text-blue-400'} />
                    <Stat label="Beta" value={fmtNum(cd.risk?.beta)} />
                    <Stat label="Risk Rating" value={cd.risk?.rating || 'N/A'} color={cd.risk?.rating === 'low' ? 'text-emerald-400' : cd.risk?.rating === 'high' ? 'text-red-400' : 'text-amber-400'} />
                  </div>

                  {/* The scorecard leads: it is the reasoning behind the
                      headline call, and it previously appeared only as text. */}
                  {cd.recommendation && (
                    <ChartSection
                      title="Recommendation Scorecard"
                      subtitle="Every factor behind the call, with its weight and drivers"
                      id="viz-scorecard"
                    >
                      <RecommendationScorecard recommendation={cd.recommendation} />
                    </ChartSection>
                  )}

                  {cd.peers && (
                    <ChartSection
                      title="Peer & Sector Comparison"
                      subtitle="What comparable companies trade at"
                      id="viz-peers"
                    >
                      <PeerComparison peers={cd.peers} />
                    </ChartSection>
                  )}

                  {/* Price Chart */}
                  <ChartSection title="Price History" subtitle="Historical closing prices with moving averages" id="viz-price">
                    <PriceChart data={cd.price_series} ma={cd.moving_averages} />
                  </ChartSection>

                  {/* Technical */}
                  <div className="grid md:grid-cols-2 gap-6">
                    <ChartSection title="RSI (14)" id="viz-rsi">
                      <RSIGauge value={cd.rsi} />
                    </ChartSection>

                    <ChartSection title="Trend Signals" id="viz-signals">
                      <TrendSignals signals={cd.trend_signals || []} />
                    </ChartSection>
                  </div>

                  {/* DCF */}
                  <ChartSection title="DCF Valuation" subtitle="Discounted cash flow intrinsic value vs current price" id="viz-dcf">
                    <DCFComparison dcf={cd.dcf} />
                  </ChartSection>

                  {/* Profitability & Valuation */}
                  <div className="grid md:grid-cols-2 gap-6">
                    <ChartSection title="Profitability" id="viz-profitability">
                      <MetricBars title="Profitability" data={cd.profitability} color={COLORS.emerald} formatter={fmtPct} />
                    </ChartSection>
                    <ChartSection title="Valuation Multiples" id="viz-valuation">
                      <MetricBars title="Valuation multiples" data={cd.valuation_multiples} color={COLORS.blue} formatter={fmtNum} />
                    </ChartSection>
                  </div>

                  {/* Growth */}
                  <ChartSection title="Growth Metrics" id="viz-growth">
                    <MetricBars title="Growth" data={cd.growth} color={COLORS.cyan} formatter={fmtPct} />
                  </ChartSection>

                  {/* Sentiment */}
                  {cd.sentiment.some((slice) => slice.value > 0) && (
                    <ChartSection title="News Sentiment" subtitle="Based on recent news articles" id="viz-sentiment">
                      <SentimentDonut data={cd.sentiment} score={cd.sentiment_score} />
                    </ChartSection>
                  )}

                  {/* Risk */}
                  <ChartSection title="Risk Metrics" id="viz-risk">
                    <div className="flex flex-wrap gap-6 items-start">
                      <RiskBadge rating={cd.risk?.rating || 'unknown'} />
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 flex-1">
                        <Stat label="Annual Volatility" value={fmtPct(cd.risk?.annual_volatility)} />
                        <Stat label="Sharpe Ratio" value={fmtNum(cd.risk?.sharpe_ratio)} />
                        <Stat label="Sortino Ratio" value={fmtNum(cd.risk?.sortino_ratio)} />
                        <Stat label="Max Drawdown" value={fmtPct(cd.risk?.max_drawdown_pct)} color="text-red-400" />
                        <Stat label="VaR (95%)" value={fmtPct(cd.risk?.var_95)} />
                        <Stat label="Beta" value={fmtNum(cd.risk?.beta)} />
                      </div>
                    </div>
                  </ChartSection>

                  {/* Revenue Segments */}
                  {cd.revenue_segments && (cd.revenue_segments.product?.length > 0 || cd.revenue_segments.geographic?.length > 0) && (
                    <div className="grid md:grid-cols-2 gap-6">
                      {cd.revenue_segments.product?.length > 0 && (
                        <ChartSection title="Revenue by Product" id="viz-rev-product">
                          <RevenueDonut title="Revenue by product" data={cd.revenue_segments.product} />
                        </ChartSection>
                      )}
                      {cd.revenue_segments.geographic?.length > 0 && (
                        <ChartSection title="Revenue by Geography" id="viz-rev-geo">
                          <RevenueDonut title="Revenue by geography" data={cd.revenue_segments.geographic} />
                        </ChartSection>
                      )}
                    </div>
                  )}

                  {/* Dividend History */}
                  {cd.dividend_history && cd.dividend_history.length > 0 && (
                    <ChartSection title="Dividend History" subtitle="Historical dividend payments per share" id="viz-dividends">
                      <DividendChart data={cd.dividend_history} />
                    </ChartSection>
                  )}

                  {/* Support / Resistance */}
                  {(cd.support_resistance?.support_20d || cd.support_resistance?.resistance_20d) && (
                    <div className="grid grid-cols-2 gap-4">
                      <Stat label="Support (20-day low)" value={fmtCurrency(cd.support_resistance.support_20d)} color="text-emerald-400" />
                      <Stat label="Resistance (20-day high)" value={fmtCurrency(cd.support_resistance.resistance_20d)} color="text-red-400" />
                    </div>
                  )}
                </div>
              );
            })()}

            {/* Footer actions */}
            <div className="flex justify-between items-center mt-6 print:hidden">
              <Link
                href="/dashboard"
                className="text-gray-400 hover:text-white transition text-sm"
              >
                &larr; Back to Dashboard
              </Link>
              <button
                onClick={handlePrint}
                className="bg-gray-800 hover:bg-gray-700 text-white text-sm px-4 py-2 rounded-lg transition"
              >
                Print / Export PDF
              </button>
            </div>
          </main>
        </div>
      )}
    </div>
  );
}

export default function ReportPage() {
  return (
    <RequireAuth>
      <ReportPageContent />
    </RequireAuth>
  );
}
