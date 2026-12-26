/**
 * The plans, and what each has, for both pricing pages (#156), so that both
 * make the same promises. Promise only what a report has.
 */

/* ── Plan definitions ──────────────────────────────────────── */
export const PLANS = [
  { id: 'free', name: 'Free', price: '$0', period: 'per month', highlight: false, cta: 'Get started', analyses: '3 analyses/day' },
  { id: 'premium', name: 'Premium', price: '$20', period: 'per month', highlight: true, cta: 'Subscribe', analyses: 'Unlimited analyses' },
];

/* ── Feature comparison data ───────────────────────────────── */
export const FEATURE_SECTIONS = [
  {
    title: 'Stock Analysis',
    subtitle: 'Company reports from SEC filings',
    features: [
      { name: 'Stock Analysis Reports', free: '3/day', premium: 'Unlimited' },
      { name: 'Business Rating', free: true, premium: true },
      { name: 'Estimated Value (DCF)', free: true, premium: true },
      { name: 'Growth Analysis', free: true, premium: true },
      { name: 'Financial Health Assessment', free: true, premium: true },
      { name: 'Profitability Analysis', free: true, premium: true },
      { name: 'Charts of Past Years', free: true, premium: true },
      { name: 'Your Own Call, from a Price You Enter', free: true, premium: true },
    ],
  },
  {
    title: 'Portfolio & Watchlist',
    subtitle: 'Keep track of your investments',
    features: [
      { name: 'Portfolio', free: true, premium: true },
      { name: 'Watchlist', free: true, premium: true },
      { name: 'Analysis History & Archive', free: true, premium: true },
      { name: 'Dashboard', free: true, premium: true },
    ],
  },
  {
    title: 'Premium Benefits',
    subtitle: 'Enhanced experience for serious investors',
    features: [
      { name: 'Unlimited Daily Analyses', free: false, premium: true },
    ],
  },
];
