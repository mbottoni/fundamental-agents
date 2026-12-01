import type { Metadata } from 'next';
import OfficePrototype from '@/components/office/OfficePrototype';

// Only for trying the idea on your own computer (#147). Not for the live site.
export const metadata: Metadata = {
  title: 'Office prototype',
  robots: { index: false, follow: false },
};

export default function OfficePrototypePage() {
  return <OfficePrototype />;
}
