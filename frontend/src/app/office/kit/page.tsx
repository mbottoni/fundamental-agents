import type { Metadata } from 'next';
import KitSheet from '@/components/office/kit/KitSheet';

export const metadata: Metadata = {
  title: 'Office kit',
  robots: { index: false, follow: false },
};

export default function KitPage() {
  return <KitSheet />;
}
