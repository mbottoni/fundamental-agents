'use client';

import { useParams } from 'next/navigation';
import RequireAuth from '@/components/RequireAuth';
import { OfficeRating } from '@/components/office/room/OfficeDesk';

export default function OfficeRatingPage() {
  const { ticker: raw } = useParams<{ ticker: string }>();
  // Next.js leaves the parameter encoded.
  let ticker = raw;
  try {
    ticker = decodeURIComponent(raw);
  } catch {
    // Not valid encoding, so not a ticker either: the API will say so.
  }
  return (
    <RequireAuth>
      <OfficeRating ticker={ticker.toUpperCase()} />
    </RequireAuth>
  );
}
