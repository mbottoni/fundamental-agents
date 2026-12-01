import type { Metadata } from 'next';
import { Inter } from 'next/font/google';
import '../styles/globals.css';
import { AuthProvider } from '@/hooks/useAuth';
import ErrorBoundary from '@/components/ErrorBoundary';

const inter = Inter({ subsets: ['latin'] });

export const metadata: Metadata = {
  title: 'StockAnalyzer AI — Company Reports from SEC Filings',
  description:
    'A business rating, an estimated value and up to five years of results, from the annual reports companies file with the SEC.',
  openGraph: {
    title: 'StockAnalyzer AI',
    description: 'Company reports from SEC filings.',
    type: 'website',
    locale: 'en_US',
    siteName: 'StockAnalyzer AI',
  },
  twitter: {
    card: 'summary_large_image',
    title: 'StockAnalyzer AI',
    description: 'Company reports from SEC filings.',
  },
  robots: {
    index: true,
    follow: true,
  },
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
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
