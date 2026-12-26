/**
 * A made-up API for the browser tests.
 *
 * Every answer has the type generated from the real API, so a renamed field
 * fails the type check rather than leaving these tests passing on old names.
 */
import { expect, test, type Page, type Route } from '@playwright/test';
import { interfaceOf, UI_COOKIE, type Ui } from '../src/lib/ui';
import type {
  AccountSubscription,
  AnalysisJob,
  AnalysisJobProgress,
  AnalysisStep,
  ChartData,
  CompanyRating,
  Portfolio,
  Report,
  Scenario,
  Token,
  User,
  YearFigures,
} from '../src/types';

/** Saves a choice of interface in the browser, as its switch does (#158). */
export async function chooseInterface(page: Page, ui: Ui): Promise<void> {
  const url = test.info().project.use.baseURL!;
  await page.context().addCookies([{ name: UI_COOKIE, value: ui, url }]);
}

/**
 * Opens a page in the interface it is part of. The office is the default, so
 * a classic page would otherwise open in the office.
 */
export async function visit(page: Page, path: string) {
  const ui = interfaceOf(path.split('?')[0]);
  if (ui) await chooseInterface(page, ui);
  return page.goto(path);
}

export const EMAIL = 'new@example.com';
export const PASSWORD = 'TestPass123';

const CREATED = '2026-06-01T12:00:00Z';

/** A year of trading days, oldest first. */
const prices: ChartData['price_series'] = Array.from({ length: 252 }, (_, day) => {
  const date = new Date(Date.UTC(2025, 5, 1 + day)).toISOString().slice(0, 10);
  const close = 150 + day / 10;
  return { date, close, high: close + 1, low: close - 1, volume: 1_000_000 + day };
});

const chartData: ChartData = {
  // A report from before the switch to SEC data. These still have to open.
  sec: null,
  ticker: 'AAPL',
  company_name: 'Apple Inc.',
  current_price: 175,
  price_series: prices,
  moving_averages: { sma_20: 174, sma_50: 170, sma_200: 160 },
  bollinger_bands: { bb_bandwidth: 0.1, bb_lower: 165, bb_middle: 174, bb_upper: 183 },
  rsi: 58.4,
  macd: { macd_line: 1, signal_line: 0.5, macd_histogram: 0.5 },
  atr: 2,
  volume_profile: { avg_volume_20: 1e6, avg_volume_50: 1e6, volume_trend: 'stable' },
  momentum: { roc_5d: 1, roc_20d: 2, roc_60d: 3 },
  trend_signals: ['Bullish: price above its 50-day average', 'Bearish: MACD falling'],
  support_resistance: {
    support_20d: 165, resistance_20d: 180, support_52w: 140, resistance_52w: 190,
  },
  profitability: [
    { name: 'Gross Margin', value: 45 },
    { name: 'ROE', value: null },
  ],
  valuation_multiples: [{ name: 'P/E', value: 30.1 }],
  growth: [
    { name: 'Revenue', value: 8 },
    { name: 'EPS', value: -3 },
  ],
  sentiment: [
    { name: 'Positive', value: 7, color: '#34d399' },
    { name: 'Neutral', value: 3, color: '#9ca3af' },
    { name: 'Negative', value: 2, color: '#f87171' },
  ],
  sentiment_score: 0.31,
  risk: {
    rating: 'moderate', annual_volatility: 27, annualized_return: 19, beta: 1.15,
    max_drawdown_pct: -18.2, sharpe_ratio: 1.1, sortino_ratio: 1.4, var_95: -3.1,
    window_start: '2025-06-01', window_end: '2026-06-01',
  },
  dcf: {
    intrinsic_value: 205, current_price: 175, wacc: 0.085, value_low: 170, value_high: 250,
    net_debt: -50_000, status: 'ok', error: null,
  },
  liquidity: { current_ratio: 1.1 },
  leverage: { de_ratio: 1.8 },
  revenue_segments: {
    product: [
      { name: 'iPhone', value: 2e11 },
      { name: 'Other', value: 2e5 },
    ],
    geographic: [{ name: 'Americas', value: 1.5e11 }],
  },
  dividend_history: [
    { date: '2025-11-10', dividend: 0.24 },
    { date: '2026-02-10', dividend: 0.25 },
  ],
  peers: {
    peer_count: 1,
    companies: [{ symbol: 'MSFT', name: 'Microsoft', market_cap: 3.1e12 }],
    comparisons: [
      {
        key: 'pe_ratio', label: 'P/E', company: 30.1, peer_median: 27, percentile: 0.66,
        premium_discount: 0.115, lower_is_better: true, verdict: '12% above the peer median',
      },
    ],
    relative_valuation_score: 58,
    sector: {
      sector: 'Technology', industry: 'Consumer Electronics', sector_pe: 28, industry_pe: 26,
      vs_sector_pe: 0.075, vs_industry_pe: 0.157, as_of: '2026-06-01',
    },
    summary: 'Slightly expensive against peers.',
  },
  earnings: {
    available: true, next_date: '2026-07-28', days_until: 57, is_imminent: false,
    eps_estimate: 1.55, beat_rate: 0.75, reports_assessed: 4, recent_surprises: [], note: null,
  },
  recommendation: {
    call: 'BUY', composite_score: 0.4, confidence: 80, coverage: 0.9,
    rationale: 'A good business at a fair price.',
    factors: [
      {
        key: 'valuation', label: 'Valuation', weight: 0.3, score: 0.6,
        drivers: ['DCF suggests 8% upside'],
      },
      { key: 'sentiment', label: 'Sentiment', weight: 0.1, score: null, drivers: [] },
    ],
  },
};

const report: Report = {
  id: 7,
  job_id: 5,
  created_at: CREATED,
  content:
    '# AAPL report\n\n## Summary\n\nA sound company.\n\n' +
    '| Measure | Value |\n|---|---|\n| P/E | 30.1 |\n\n## Risks\n\nSome.',
  chart_data: chartData,
};

const year = (
  year_end: string, revenue: number, net: number, cash: number | null
): YearFigures => ({
  year_end, revenue, operating_income: net * 1.1, net_income: net, free_cash_flow: cash,
});

/** From SEC filings: losses every year, a missing figure and another currency. */
export const secReport: Report = {
  id: 8,
  job_id: 6,
  created_at: CREATED,
  content:
    '# Losses Inc. (LOSS)\n\n## Summary\n\nThe business is rated **weak** (0.04).\n\n' +
    '**This report has no buy, hold or sell call.** To get one, enter a price on the ' +
    '[Ratings page](/rating/LOSS).\n\n## About This Report\n\nThis is not financial advice.',
  chart_data: {
    ...chartData,
    ticker: 'LOSS',
    company_name: 'Losses Inc.',
    profitability: [
      { name: 'Gross margin', value: -12 },
      { name: 'Return on equity', value: -40 },
    ],
    growth: [
      { name: 'Revenue, one year', value: 29.2 },
      { name: 'Net income, one year', value: null },
    ],
    sec: {
      source: 'SEC EDGAR',
      year_end: '2025-12-31',
      currency: 'JPY',
      form: '20-F',
      business: { label: 'weak', score: 0.04, reason: null, parts: {}, drivers: [] },
      estimated_value: { reason: 'Negative cash flow.', warnings: [] },
      checks: ['It made a loss: net income was -JPY 1.33T.'],
      // Two of these end in 2022, and must not become one.
      years: [
        year('2022-01-01', 1.2e12, -6.8e11, null),
        year('2022-12-31', 2.1e12, -8e11, -5e10),
        year('2023-12-31', 2.8e12, -8.4e11, 8e10),
        year('2024-12-31', 3.6e12, -1.28e12, 9e10),
        year('2025-12-31', 4.7e12, -1.33e12, 1.1e11),
      ],
    },
  },
};

const rating: CompanyRating = {
  ticker: 'AAPL',
  source: 'SEC EDGAR',
  year_end: '2025-09-27',
  currency: 'USD',
  form: '10-K',
  business: {
    label: 'average', score: 0.59, reason: null,
    parts: { quality: 0.94, growth: 0.7, financial_health: null },
    drivers: ['ROE of 117.9%'],
  },
  accepts_price: true,
  price_rating: {
    label: 'fair', score: -0.24, reason: null,
    parts: { pe_ratio: -0.18, fcf_yield: -0.04, ev_ebitda: null },
    drivers: ['P/E of 27.8'],
  },
  estimated_value: {
    low: 129.22, central: 149.42, high: 176.96, reason: null,
    warnings: ['The value is probably understated.'],
  },
  entered: { price: 250, priced_on: '2026-06-01', call: 'hold', year_end: '2025-09-27' },
  price_position: 'above',
  call: 'hold',
};

const scenario: Scenario = {
  value: 149.42,
  reason: null,
  warnings: ['The value is probably understated.'],
  defaults: { discount_rate: 0.09, growth: 0.05, terminal_growth: 0.025, margin: 0.28 },
};

const portfolio: Portfolio = {
  holdings: [
    {
      id: 1, ticker: 'AAPL', quantity: 10, cost_per_share: 100, cost: 1000, price: 150,
      priced_on: '2026-06-01', is_current: true, value: 1500, gain: 500, gain_fraction: 0.5,
      weight: 1, call: 'hold', call_on: '2026-05-20', opened_on: '2025-01-02', notes: 'A note',
    },
    {
      id: 2, ticker: 'KO', quantity: 5, cost_per_share: 60, cost: 300, price: 50,
      priced_on: '2025-06-01', is_current: false, value: 250, gain: -50,
      gain_fraction: -1 / 6,
    },
  ],
  summary: {
    counted: 1, left_out: 1, cost: 1000, value: 1500, gain: 500, gain_fraction: 0.5,
  },
};

const noHoldings: Portfolio = { holdings: [], summary: { counted: 0, left_out: 0 } };

/** The only token in an emailed link that works. */
export const LINK_TOKEN = 'good.link-token';

const alerts = [
  {
    id: 1, ticker: 'AAPL', kind: 'price_target', message: 'AAPL passed your target.',
    triggered_value: 200, read: false, created_at: CREATED,
  },
  {
    id: 2, ticker: 'KO', kind: 'score_move', message: 'The score for KO changed.',
    triggered_value: null, read: true, created_at: CREATED,
  },
];

// These pages use FMP data, and their answers have no generated types.
const mover = { symbol: 'AAPL', name: 'Apple', price: 175, change: -2, changesPercentage: -1.1 };
const oldPages: Record<string, unknown> = {
  'GET /market/gainers': [mover],
  'GET /market/losers': [mover],
  'GET /market/most-active': [mover],
  'GET /market/sector-performance': [
    { sector: 'Technology', changesPercentage: 1.2, date: '2026-06-01', exchange: 'NASDAQ' },
    { sector: 'Energy', changesPercentage: -0.8, date: '2026-06-01', exchange: 'NASDAQ' },
  ],
  'GET /screener/': [
    {
      symbol: 'AAPL', companyName: 'Apple Inc.', marketCap: 3e12, sector: 'Technology',
      industry: 'Consumer Electronics', price: 175, beta: 1.2, volume: 5e7,
      lastAnnualDividend: 1, exchangeShortName: 'NASDAQ', country: 'US',
    },
  ],
  'GET /market/lists': [
    { id: 'tech', name: 'Technology', description: 'Large companies.', count: 1 },
  ],
  'GET /market/lists/tech': {
    id: 'tech', name: 'Technology', description: 'Large companies.',
    stocks: [
      {
        ticker: 'AAPL', name: 'Apple', price: 175, change: -2, change_pct: -1.1,
        market_cap: 3e12, volume: 5e7,
      },
    ],
  },
  'GET /chart/AAPL': {
    ticker: 'AAPL',
    name: 'Apple Inc.',
    dates: prices.map((day) => day.date),
    ohlcv: prices.map((day) => ({ ...day, open: day.close })),
    indicators: { sma20: prices.map((day) => day.close) },
  },
};

/** The status of the analysis, its steps, or an error's number. */
type Check =
  | AnalysisJob['status']
  | number
  | {
      status: AnalysisJob['status'];
      steps: [AnalysisStep['name'], AnalysisStep['state']][];
      attempts?: number;
      /** The reason for a failure. */
      message?: string;
    };

/** Unlike the rest of `POST /auth/`, these need a sign-in. */
const ACCOUNT_CHANGES = [
  'POST /auth/change-password',
  'POST /auth/sign-out-everywhere',
  'POST /auth/delete-account',
];

export class FakeApi {
  /** Who is signed in. Only the first user has holdings. */
  userId = 1;
  /** The only access token that works. */
  private accessToken = 'good';
  /** The only refresh token that works. Each works once. */
  private refreshToken = 'good-refresh';
  private issued = 0;
  /** The plan and subscriptions on the Account page. */
  subscription: AccountSubscription = { plan: 'free', by_address: false, pages: [] };
  /** What each request for one of Stripe's pages asked for. */
  readonly portals: unknown[] = [];
  /** What the user's watchlist has noticed. */
  alerts = alerts;
  /** Analyses from before the test. */
  earlier: AnalysisJob[] = [];
  /** Requests to answer with this error, such as "GET /ratings/AAPL". */
  readonly failing = new Map<string, number>();
  /** Failing ones with no message, as from the proxy and not the API. */
  readonly withoutMessage = new Set<string>();
  /** Requests that cannot connect. An error above is still an answer. */
  readonly unreachable = new Set<string>();
  /** What each check of the analysis finds: its status, or an error's number. */
  checks: Check[] = ['complete'];
  /** The server already has this report, so it answers at once. */
  onFile = false;
  /** Every request, such as "POST /analysis/". */
  readonly requests: string[] = [];
  /** The status each check of the analysis said the page already had. */
  readonly waits: (string | null)[] = [];
  private readonly unexpected: string[] = [];
  private site = '';
  private job: AnalysisJob | null = null;
  private registered: { email: string; password: string } | null = null;
  private readonly held = new Map<string, Promise<void>>();
  private readonly heldAnswers = new Map<string, Promise<void>>();

  /** Keeps these requests waiting until the function this returns is called. */
  hold(name: string): () => void {
    return FakeApi.holdIn(this.held, name);
  }

  /** Acts on these requests at once, but keeps their answers waiting. */
  holdAnswer(name: string): () => void {
    return FakeApi.holdIn(this.heldAnswers, name);
  }

  private static holdIn(held: Map<string, Promise<void>>, name: string): () => void {
    let release!: () => void;
    held.set(name, new Promise((resolve) => (release = resolve)));
    return () => {
      held.delete(name);
      release();
    };
  }

  /** Whether this refresh token still works. An expired access token does not change that. */
  canRefresh(refreshToken: string | null): boolean {
    return refreshToken === this.refreshToken;
  }

  /** As if the access token had run out. The refresh token still works. */
  expireAccessToken(): void {
    this.accessToken = 'none works until the next refresh';
  }

  /** Lets the sign-in form work without signing up first. */
  allowSignIn(): void {
    this.registered = { email: EMAIL, password: PASSWORD };
  }

  static async start(page: Page): Promise<FakeApi> {
    const api = new FakeApi();
    await api.alsoAnswer(page);
    return api;
  }

  /** Answers another tab too. */
  async alsoAnswer(page: Page): Promise<void> {
    page.on('pageerror', (error) => this.unexpected.push(`page error: ${error.message}`));
    await page.route('**/api/v1/**', (route) => this.handle(route));
  }

  /** Signs the page in without using the form. */
  async signIn(page: Page): Promise<void> {
    await page.addInitScript(() => localStorage.setItem('token', 'good'));
  }

  /** Fails if a page broke, or asked for something this does not know. */
  expectNothingUnexpected(): void {
    expect(this.unexpected).toEqual([]);
  }

  private async handle(route: Route): Promise<void> {
    const request = route.request();
    // The page and the API have different addresses here, unlike on the live
    // site, so the browser asks for permission first.
    const headers = {
      'Access-Control-Allow-Origin': '*',
      'Access-Control-Allow-Headers': 'authorization, content-type',
      'Access-Control-Allow-Methods': 'GET, POST, PUT, PATCH, DELETE',
    };
    if (request.method() === 'OPTIONS') return route.fulfill({ status: 204, headers });

    this.site = request.frame().url();
    const url = new URL(request.url());
    const path = url.pathname.replace(/^.*\/api\/v1/, '');
    const name = `${request.method()} ${path}`;
    this.requests.push(name);
    if (this.unreachable.has(name)) return route.abort();
    if (name === 'GET /analysis/5') this.waits.push(url.searchParams.get('wait_while'));
    await this.held.get(name);
    const isPublic =
      (name.startsWith('POST /auth/') && !ACCOUNT_CHANGES.includes(name)) ||
      name === 'GET /auth/registration';
    const signedIn = request.headers().authorization === `Bearer ${this.accessToken}`;
    const [status, json] =
      isPublic || signedIn
        ? this.answer(name, request.postData() ?? '')
        : [401, { detail: 'Could not validate credentials.' }];
    await this.heldAnswers.get(name);
    return route.fulfill({ status, headers, json });
  }

  private tokens(): Token {
    return {
      access_token: this.accessToken,
      refresh_token: this.refreshToken,
      token_type: 'bearer',
    };
  }

  /** New ones, which end the ones before. */
  private newTokens(): Token {
    this.issued += 1;
    this.accessToken = `access-${this.issued}`;
    this.refreshToken = `refresh-${this.issued}`;
    return this.tokens();
  }

  private answer(name: string, body: string): [number, unknown] {
    const failure = this.failing.get(name);
    if (failure) return [failure, this.withoutMessage.has(name) ? undefined : { detail: 'An error.' }];
    const user: User = {
      id: this.userId, email: EMAIL, is_verified: true, subscription_status: 'free',
    };
    switch (name) {
      case 'GET /auth/registration':
        return [200, { mode: 'open' }];
      case 'POST /auth/register':
        this.registered = JSON.parse(body);
        return [201, user];
      case 'POST /auth/login': {
        const form = new URLSearchParams(body);
        const matches =
          form.get('username') === this.registered?.email &&
          form.get('password') === this.registered?.password;
        return matches
          ? [200, this.tokens()]
          : [401, { detail: 'Incorrect email or password.' }];
      }
      case 'POST /auth/reset-password': {
        const { token, new_password: password } = JSON.parse(body);
        if (token !== LINK_TOKEN) return [400, { detail: 'This reset link is invalid, has expired or has already been used.' }];
        this.registered = { email: EMAIL, password };
        return [200, { message: 'Password reset.' }];
      }
      case 'POST /auth/refresh':
        return JSON.parse(body).refresh_token === this.refreshToken
          ? [200, this.newTokens()]
          : [401, { detail: 'Token expired or invalid.' }];
      case 'POST /auth/log-out':
        if (JSON.parse(body).refresh_token === this.refreshToken) this.newTokens();
        return [204, undefined];
      case 'POST /auth/change-password': {
        const { current_password: current, new_password: password } = JSON.parse(body);
        if (current !== this.registered?.password)
          return [400, { detail: 'Your current password is not correct.' }];
        this.registered = { email: EMAIL, password };
        return [200, this.newTokens()];
      }
      case 'POST /auth/sign-out-everywhere':
        this.newTokens();
        return [204, undefined];
      case 'POST /auth/delete-account':
        if (JSON.parse(body).password !== this.registered?.password)
          return [400, { detail: 'Your password is not correct.' }];
        this.registered = null;
        this.newTokens();
        return [204, undefined];
      case 'POST /auth/verify-email':
        return JSON.parse(body).token === LINK_TOKEN
          ? [200, { message: 'Email verified.' }]
          : [400, { detail: 'Invalid or expired verification link.' }];
      case 'GET /auth/me':
        return [200, user];
      case 'GET /stripe/subscription':
        return [200, this.subscription];
      case 'POST /stripe/portal-session':
        this.portals.push(JSON.parse(body));
        // Not Stripe's real address, so that a test can never reach it.
        return [200, { url: new URL('/login?from=stripe', this.site).href }];
      case 'GET /auth/export':
        return [200, { account: { email: EMAIL }, holdings: [{ ticker: 'AAPL' }] }];
      case 'GET /alerts/':
        return [200, {
          unread_count: this.alerts.filter((alert) => !alert.read).length,
          alerts: this.alerts,
        }];
      case 'GET /dashboard/stats':
        return [
          200,
          {
            total_analyses: this.job ? 1 : 0,
            analyses_today: this.job ? 1 : 0,
            free_tier_daily_limit: 3,
          },
        ];
      case 'GET /analysis/':
        return [200, this.job ? [this.job, ...this.earlier] : this.earlier];
      case 'POST /analysis/':
        this.job = {
          id: 5, ticker: JSON.parse(body).ticker, status: this.onFile ? 'complete' : 'pending',
          user_id: 1, created_at: CREATED, report_id: this.onFile ? report.id : null,
        };
        return [202, this.job];
      case 'GET /analysis/5': {
        if (!this.job) return [404, { detail: 'Not found.' }];
        // The last one repeats.
        const check = this.checks.length > 1 ? this.checks.shift() : this.checks[0];
        if (typeof check === 'number') return [check, { detail: 'An error.' }];
        const { status, steps = [], attempts = undefined, message = 'No statements were found.' } =
          typeof check === 'object' ? check : { status: check ?? 'complete' };
        this.job = {
          ...this.job,
          status,
          report_id: status === 'complete' ? report.id : null,
          error_message: status === 'failed' ? message : null,
        };
        const found: AnalysisJobProgress = {
          ...this.job,
          // As the server counts: 0 until a worker first takes it.
          attempts: attempts ?? (status === 'pending' ? 0 : 1),
          steps: steps.map(([name, state]) => ({
            name, state, started_at: CREATED, ended_at: state === 'working' ? null : CREATED,
          })),
          progress: `${attempts ?? 1}.${JSON.stringify(steps).length}`,
        };
        return [200, found];
      }
      case 'GET /reports/7':
        return [200, report];
      case 'GET /reports/8':
        return [200, secReport];
      case 'GET /ratings/AAPL':
        return [200, rating];
      case 'GET /ratings/MSFT':
        return [200, { ...rating, ticker: 'MSFT', entered: null }];
      case 'GET /ratings/AAPL/scenario':
        return [200, scenario];
      case 'DELETE /ratings/AAPL/price':
        return [204, undefined];
      case 'GET /portfolio/':
        return [200, this.userId === 1 ? portfolio : noHoldings];
      default:
        if (name in oldPages) return [200, oldPages[name]];
        this.unexpected.push(name);
        return [404, { detail: `The made-up API has no ${name}.` }];
    }
  }
}
