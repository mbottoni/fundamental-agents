import { cookies } from 'next/headers';
import React from 'react';
import ClassicPricing from '@/components/pricing/ClassicPricing';
import OfficePricing from '@/components/office/room/OfficePricing';
import { chosen, UI_COOKIE } from '@/lib/ui';

/** One address in both interfaces (#156), so the server reads the choice. */
export default async function Pricing() {
  const ui = chosen((await cookies()).get(UI_COOKIE)?.value);
  return ui === 'classic' ? <ClassicPricing /> : <OfficePricing />;
}
