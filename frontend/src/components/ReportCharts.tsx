'use client';

import React from 'react';
import type { ChartData } from '@/types';
import SecReportCharts from './SecReportCharts';
import ChartSection from './charts/ChartSection';
import DCFComparison from './charts/DCFComparison';
import DividendChart from './charts/DividendChart';
import MetricBars from './charts/MetricBars';
import PeerComparison from './charts/PeerComparison';
import PriceChart from './charts/PriceChart';
import RecommendationScorecard from './charts/RecommendationScorecard';
import RevenueDonut from './charts/RevenueDonut';
import RiskBadge from './charts/RiskBadge';
import RSIGauge from './charts/RSIGauge';
import SentimentDonut from './charts/SentimentDonut';
import Stat from './charts/Stat';
import TrendSignals from './charts/TrendSignals';
import { COLORS } from './charts/chartTheme';
import { fmtCurrency, fmtNum, fmtPct } from './charts/format';

/** The report's charts and figures. Loaded apart from its text: see the report page. */
export default function ReportCharts({ data: cd }: { data: ChartData }) {
  // Everything below is for the older reports, which still have to open.
  if (cd.sec) return <SecReportCharts data={cd} sec={cd.sec} />;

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
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-4 flex-1 basis-56 min-w-0">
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
}
