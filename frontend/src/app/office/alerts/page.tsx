'use client';

import RequireAuth from '@/components/RequireAuth';
import { MessageBoard } from '@/components/office/room/OfficeRooms';

export default function OfficeAlertsPage() {
  return (
    <RequireAuth>
      <MessageBoard />
    </RequireAuth>
  );
}
