'use client';

import Link from 'next/link';
import React from 'react';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import { useAuth } from '@/hooks/useAuth';
import PixelText from '../art/PixelText';
import { Button, Kit, Message } from '../kit';

/** A room of the office: a way back, a title, and what to know about it. */
export default function RoomFrame({
  title,
  note,
  children,
}: {
  title: string;
  note?: React.ReactNode;
  children: React.ReactNode;
}) {
  const { logout } = useAuth();
  return (
    <Kit>
      <main className="mx-auto max-w-5xl px-4 py-6">
        <nav className="mb-6 flex flex-wrap items-center justify-between gap-6">
          <Link href="/office" className="font-semibold underline underline-offset-4">
            Back to the office
          </Link>
          <div className="flex flex-wrap items-center gap-6">
            <InterfaceSwitch to="classic" className="underline underline-offset-4" />
            <Button onClick={logout}>Log Out</Button>
          </div>
        </nav>
        <h1 className="mb-4">
          <PixelText text={title} size={4} />
        </h1>
        {note && (
          <div className="mb-6">
            <Message>{note}</Message>
          </div>
        )}
        {children}
      </main>
    </Kit>
  );
}

/** Classic's own parts are drawn for a dark page, so they get one: a screen. */
export function Screen({ children }: { children: React.ReactNode }) {
  return <div className="space-y-6 bg-gray-950 p-0 text-white sm:p-6">{children}</div>;
}
