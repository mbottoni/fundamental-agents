'use client';

import RequireAuth from '@/components/RequireAuth';
import { OfficeDesk } from '@/components/office/room/OfficeDesk';

export default function OfficeDeskPage() {
  return (
    <RequireAuth>
      <OfficeDesk />
    </RequireAuth>
  );
}
