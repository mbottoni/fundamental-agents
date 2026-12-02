import type { Metadata } from 'next';
import RequireAuth from '@/components/RequireAuth';
import OfficeRoom from '@/components/office/room/OfficeRoom';

export const metadata: Metadata = { title: 'The office', robots: { index: false, follow: false } };

export default function OfficePage() {
  return (
    <RequireAuth>
      <OfficeRoom />
    </RequireAuth>
  );
}
