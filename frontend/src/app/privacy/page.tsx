import LegalPage from '@/components/legal/LegalPage';
import { PRIVACY } from '@/lib/legalText';

export const metadata = { title: 'Privacy | StockAnalyzer' };

export default function Privacy() {
  return <LegalPage doc={PRIVACY} />;
}
