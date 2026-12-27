import LegalPage from '@/components/legal/LegalPage';
import { METHOD } from '@/lib/legalText';

export const metadata = { title: 'How reports are made | StockAnalyzer' };

export default function Methodology() {
  return <LegalPage doc={METHOD} />;
}
