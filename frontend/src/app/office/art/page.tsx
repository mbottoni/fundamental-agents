import type { Metadata } from 'next';
import ArtSheet from '@/components/office/art/ArtSheet';

export const metadata: Metadata = {
  title: 'Office art',
  robots: { index: false, follow: false },
};

export default function ArtPage() {
  return <ArtSheet />;
}
