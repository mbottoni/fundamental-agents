/**
 * What the home page says, in both interfaces (#156), so that they make the
 * same promises. Promise only what a report has: `e2e/data.spec.ts` looks for
 * old claims.
 */
export const HOME_LEAD =
  'A business rating, an estimated value and up to five years of results, from the annual reports companies file with the SEC.';

export const HOME_FEATURES = [
  {
    title: 'Past Years in Charts',
    description:
      'Up to five years of revenue, operating income, net income and free cash flow, as charts and as a table.',
  },
  {
    title: 'Business Rating',
    description:
      'Strong, average or weak, from profitability, growth and financial health, with the figures behind it. Some companies, such as banks, cannot be rated.',
  },
  {
    title: 'Growth',
    description:
      'How revenue, net income and earnings per share changed in a year, and the yearly rate for revenue and net income over three.',
  },
  {
    title: 'Estimated Value',
    description:
      'A range from a discounted cash flow (DCF) at three rates, when there is enough data. You can try your own assumptions on the Ratings page.',
  },
  {
    title: 'Your Own Call',
    description:
      'Enter a share price to get a buy, hold or sell call, if the company can have one. Other users cannot see your price or your call.',
  },
  {
    title: 'Portfolio',
    description:
      'Keep a list of your holdings, with their cost, their value at the prices you enter, and your last saved call.',
  },
] as const;
