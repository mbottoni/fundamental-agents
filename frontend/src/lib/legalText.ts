/**
 * The terms, the privacy page and how reports are made (#46), for both
 * interfaces, so that both say the same. Keep the privacy page true to what
 * the code stores: a new table that belongs to a user is listed in
 * `services/export.py`, and should be described here too.
 */
export type LegalSection = { heading: string; paragraphs: string[] };
export type LegalDoc = { path: string; title: string; updated: string; intro: string; sections: LegalSection[] };

export const NOT_ADVICE =
  'Automated analysis of company filings, not investment advice. It knows nothing about your circumstances.';

export const TERMS: LegalDoc = {
  path: '/terms',
  title: 'Terms of use',
  updated: '2026-12-27',
  intro: 'These terms apply to anyone who uses StockAnalyzer. By creating an account you accept them.',
  sections: [
    {
      heading: 'What the site is',
      paragraphs: [
        'StockAnalyzer makes reports about US-listed companies from the annual reports they file with the SEC. A report rates the business and estimates a value from those figures. It never holds a price, and never says to buy, hold or sell.',
        'If you type in a price yourself, the site can show a call for that price. That call is a rule applied to your number, shown only to you.',
      ],
    },
    {
      heading: 'Not investment advice',
      paragraphs: [
        'Nothing on the site is investment, financial, tax or legal advice, or a recommendation to buy or sell anything. The site knows nothing about your circumstances, aims or the risks you can take. Decide for yourself, and ask a qualified adviser if you need advice.',
        'Figures can be months old, incomplete or wrong, because they are read automatically from filings. Check the filing before relying on one. The ratings have not been tested against later returns. See how reports are made.',
      ],
    },
    {
      heading: 'Your account',
      paragraphs: [
        'Use an email address that is yours, and keep your password to yourself. One account is for one person.',
        'You can export everything stored about you, and delete your account, from the Account page at any time.',
      ],
    },
    {
      heading: 'Plans and payment',
      paragraphs: [
        'The free plan has a limited number of analyses each day. Premium is a monthly subscription, paid through Stripe, and has no daily limit.',
        'You can cancel at any time through Stripe’s billing page, linked from the Account page; that stops future payments. Prices and plans may change; a new price applies only from a later period, after notice.',
      ],
    },
    {
      heading: 'Fair use',
      paragraphs: [
        'Do not try to get round the limits, reach other people’s data, overload the site or collect its pages automatically. Accounts that do may be suspended or closed.',
      ],
    },
    {
      heading: 'Where the data comes from',
      paragraphs: [
        'Company figures come from the SEC’s EDGAR system, which is free to reuse. The SEC has not reviewed or approved these reports.',
      ],
    },
    {
      heading: 'No guarantee',
      paragraphs: [
        'The site is provided as it is, without any promise that it is correct, complete or always available. It may change or stop. As far as the law allows, we are not liable for losses from using it, or from decisions made with it. Nothing here limits rights that the law does not let a contract take away.',
      ],
    },
    {
      heading: 'Changes',
      paragraphs: ['These terms may change. The date above says when they last did.'],
    },
  ],
};

export const PRIVACY: LegalDoc = {
  path: '/privacy',
  title: 'Privacy',
  updated: '2026-12-27',
  intro: 'What StockAnalyzer stores about you, why, and for how long. It is kept to what the site needs to work.',
  sections: [
    {
      heading: 'What is stored',
      paragraphs: [
        'Your account: your email address, a scrambled form of your password (never the password itself), whether you have confirmed your address, and your plan.',
        'What you do: the analyses you ask for and their reports, your watchlist, your portfolio’s holdings, and any prices you type in.',
        'Sign-ins: a record for each device you are signed in on, so that you can sign out everywhere.',
        'Payment: Stripe’s numbers for your customer record and subscriptions, and their status. Card details go to Stripe and never reach this site.',
      ],
    },
    {
      heading: 'Who can see it',
      paragraphs: [
        'Your holdings and the prices you type in are only for you. A report contains nothing about you, so another person who asks about the same company may be given a copy of it.',
        'Stripe handles payments, under its own privacy policy. If email is set up, messages to you (confirming your address, resetting your password) go through an email provider. Error reports, when turned on, leave out your address and what you sent. Nothing is sold, and there are no advertising or tracking scripts.',
        'The SEC is asked for companies’ filings, and is told nothing about you.',
      ],
    },
    {
      heading: 'In your browser',
      paragraphs: [
        'Your browser keeps your sign-in in its local storage, and a cookie named "ui" for the look you chose (the office or classic). Neither is used for tracking.',
      ],
    },
    {
      heading: 'How long it is kept',
      paragraphs: [
        'Until you delete your account. Deleting it removes your data at once, and ends your subscriptions at Stripe first. Copies in the daily backups go as those backups are replaced, after about two weeks. A list of random numbers is kept, without your address, so that a deleted account is not brought back from a backup.',
        'The server’s logs record addresses (IP) and the pages asked for, to keep the site running and safe. They are overwritten as they fill.',
      ],
    },
    {
      heading: 'Your choices',
      paragraphs: [
        'On the Account page you can download everything stored about you, sign out everywhere, change your password and delete your account.',
      ],
    },
    {
      heading: 'Changes',
      paragraphs: ['This page will change when what is stored changes. The date above says when it last did.'],
    },
  ],
};

export const METHOD: LegalDoc = {
  path: '/methodology',
  title: 'How reports are made',
  updated: '2026-12-27',
  intro: 'What a report says, where its figures come from, and what it cannot tell you.',
  sections: [
    {
      heading: 'The figures',
      paragraphs: [
        'Every figure comes from the annual reports the company has filed with the SEC. The newest can be many months old. A figure that is not found, or that does not add up with the others, is shown as not available. It does not mean zero.',
      ],
    },
    {
      heading: 'The business rating',
      paragraphs: [
        'Strong, average or weak, from three parts: profitability and quality, growth, and financial health. Each part scores the company’s ratios against fixed cut-offs. Companies whose statements have no current assets or liabilities, such as banks, and statements over about a year and a half old, get no rating.',
      ],
    },
    {
      heading: 'The estimated value',
      paragraphs: [
        'A discounted cash flow at discount rates of 8%, 9% and 10%, starting from a typical year of free cash flow rather than the newest alone. It is an estimate from simple assumptions, and it does not count towards any rating.',
      ],
    },
    {
      heading: 'Price and call',
      paragraphs: [
        'A report never holds a price or a call. If you type in a price, and it can be compared with the statements, the site rates it as cheap, fair or expensive, and with both ratings shows a call from a fixed table. That is shown only to you, and only for a price from the last 30 days.',
      ],
    },
    {
      heading: 'What it cannot tell you',
      paragraphs: [
        'The cut-offs were chosen by looking at a small number of companies, and the ratings have not been tested against later returns. A report does not know about news, the economy, the company’s plans or your own situation. It is a summary of past figures, not a forecast and not advice.',
      ],
    },
  ],
};

export const LEGAL_LINKS = [
  { href: TERMS.path, label: 'Terms' },
  { href: PRIVACY.path, label: 'Privacy' },
  { href: METHOD.path, label: 'How reports are made' },
];
