import type { Metadata } from 'next';
import { connection } from 'next/server';
import { Inter } from 'next/font/google';
import '../styles/globals.css';
import { AuthProvider } from '@/hooks/useAuth';
import ErrorBoundary from '@/components/ErrorBoundary';

const inter = Inter({ subsets: ['latin'] });

export const metadata: Metadata = {
  title: 'StockAnalyzer — Company Reports from SEC Filings',
  description:
    'A business rating, an estimated value and up to five years of results, from the annual reports companies file with the SEC.',
  openGraph: {
    title: 'StockAnalyzer',
    description: 'Company reports from SEC filings.',
    type: 'website',
    locale: 'en_US',
    siteName: 'StockAnalyzer',
  },
  twitter: {
    card: 'summary_large_image',
    title: 'StockAnalyzer',
    description: 'Company reports from SEC filings.',
  },
  robots: {
    index: true,
    follow: true,
  },
};

export default async function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  // Made for each request, not ahead of time: the security policy's nonce
  // (#42, `middleware.ts`) is new each time, and Next.js puts it on its scripts.
  await connection();
  return (
    <html lang="en">
      <body className={inter.className}>
        <ErrorBoundary>
          <AuthProvider>{children}</AuthProvider>
        </ErrorBoundary>
      </body>
    </html>
  );
}
