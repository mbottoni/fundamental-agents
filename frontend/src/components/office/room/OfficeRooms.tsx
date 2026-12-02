'use client';

import React from 'react';
import AccountSections, { SignedInAs } from '@/components/AccountSections';
import AlertsContent from '@/components/AlertsContent';
import RoomFrame, { Screen } from './Frame';

/** The account office (#155). Plain, with every warning and confirmation. */
export function AccountOffice() {
  return (
    <RoomFrame title="Account office">
      <Screen>
        <SignedInAs />
        <AccountSections />
      </Screen>
    </RoomFrame>
  );
}

/** The message board: saved alerts (#155). */
export function MessageBoard() {
  return (
    <RoomFrame
      title="Message board"
      note="New analyses do not raise alerts. These are the alerts you have already been sent."
    >
      <Screen>
        <AlertsContent heading={<p className="text-gray-400">Your saved alerts.</p>} />
      </Screen>
    </RoomFrame>
  );
}
