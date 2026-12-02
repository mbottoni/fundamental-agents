'use client';

import { useParams } from 'next/navigation';
import RequireAuth from '@/components/RequireAuth';
import OfficeReport from '@/components/office/room/OfficeReport';

export default function OfficeReportPage() {
  const { id } = useParams<{ id: string }>();
  return (
    <RequireAuth>
      <OfficeReport reportId={id} />
    </RequireAuth>
  );
}
