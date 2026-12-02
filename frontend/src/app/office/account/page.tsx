'use client';

import RequireAuth from '@/components/RequireAuth';
import { AccountOffice } from '@/components/office/room/OfficeRooms';

export default function OfficeAccountPage() {
  return (
    <RequireAuth>
      <AccountOffice />
    </RequireAuth>
  );
}
