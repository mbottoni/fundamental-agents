// Types shared across the app.
//
// Anything the backend defines is DERIVED from `./api.ts`, which is generated
// from the FastAPI OpenAPI document (`npm run gen:types`). These used to be
// retyped by hand and drifted silently — `ChartData.macd` declared a
// `histogram` field the backend has always called `macd_histogram`, and
// nothing failed, because a mismatched field simply reads as undefined.
//
// Only view models with no server counterpart are still written out below.

import type { components } from './api';

type Schemas = components['schemas'];

// --- User ---
export type User = Schemas['User'];
export type PasswordChange = Schemas['PasswordChange'];
export type Token = Schemas['Token'];
export type AccountDeletion = Schemas['AccountDeletion'];
export type AccountSubscription = Schemas['AccountSubscription'];
export type BillingPage = Schemas['BillingPage'];
export type SubscriptionView = Schemas['SubscriptionView'];
export type PortalSession = Schemas['PortalSession'];

// --- Auth (client-side shapes; the token response is not modelled server-side) ---
export interface LoginResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface AuthContextType {
  token: string | null;
  user: User | null;
  login: (token: string, refreshToken?: string) => void;
  /** Ends the session on the server too, if it can be reached. */
  logout: () => void;
  /** Only in this browser, for when the session has already ended. */
  forget: () => void;
  isAuthenticated: boolean;
  isLoading: boolean;
  /** The site could not check who is signed in. Not the same as signed out. */
  isUnavailable: boolean;
  retry: () => void;
}

// --- Analysis Jobs ---
// The backend types `status` as a plain string; the union is a frontend
// refinement, so it is layered over the generated shape rather than replacing
// it. Everything else on the job comes from the server.
export type JobStatus =
  | 'pending'
  | 'gathering_data'
  | 'analyzing'
  | 'generating_report'
  | 'complete'
  | 'failed';

export type AnalysisJob = Omit<Schemas['AnalysisJob'], 'status'> & {
  status: JobStatus;
};

/** One job, with the steps that really ran. Only following a job gives these. */
export type AnalysisJobProgress = Omit<Schemas['AnalysisJobProgress'], 'status'> & {
  status: JobStatus;
};
export type AnalysisStep = Schemas['AnalysisStep'];

// --- Reports ---
export type Report = Schemas['Report'];

// --- Company ratings ---
export type CompanyRating = Schemas['CompanyRating'];
export type Scenario = Schemas['Scenario'];

// --- Portfolio ---
export type Portfolio = Schemas['Portfolio'];
export type Holding = Schemas['HoldingView'];
export type HoldingCreate = Schemas['HoldingCreate'];
// Only what is sent changes, so every field can be left out.
export type HoldingUpdate = Partial<Schemas['HoldingUpdate']>;

// --- Watchlist ---
export type WatchlistItem = Schemas['WatchlistItem'];

// --- Dashboard ---
export interface DashboardStats {
  total_analyses: number;
  completed_analyses: number;
  failed_analyses: number;
  pending_analyses: number;
  tickers_analyzed: string[];
  watchlist_count: number;
  subscription_status: string;
  is_premium: boolean;
}

export interface StockQuote {
  symbol: string;
  name: string;
  price: number;
  change: number;
  changesPercentage: number;
  volume: number;
  marketCap: number;
  dayHigh: number;
  dayLow: number;
  previousClose: number;
}

export interface SearchResult {
  symbol: string;
  name: string;
  currency: string;
  stockExchange: string;
}

// --- Chart Data (structured data for visualizations) ---
//
// All generated. `ChartData` is the contract with `_build_chart_data()` in the
// orchestrator; the nested aliases exist because components take the pieces as
// props.
export type ChartData = Schemas['ChartData'];
export type SecReportData = Schemas['SecReportData'];
export type YearFigures = Schemas['YearFigures'];
export type PricePoint = Schemas['PricePoint'];
export type BarDataPoint = Schemas['BarDataPoint'];
export type SentimentSlice = Schemas['SentimentSlice'];
export type PeerComparison = Schemas['PeerMetricComparison'];
export type RecommendationFactor = Schemas['RecommendationFactor'];

// --- API Errors ---
export interface ApiError {
  detail: string;
}
