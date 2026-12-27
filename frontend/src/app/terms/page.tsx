import LegalPage from '@/components/legal/LegalPage';
import { TERMS } from '@/lib/legalText';

export const metadata = { title: 'Terms of use | StockAnalyzer' };

export default function Terms() {
  return <LegalPage doc={TERMS} />;
}
