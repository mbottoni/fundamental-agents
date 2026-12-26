import { cookies } from 'next/headers';
import React from 'react';
import ClassicRegister from '@/components/auth/ClassicRegister';
import { OfficeRegister } from '@/components/office/room/OfficeSignIn';
import { chosen, UI_COOKIE } from '@/lib/ui';

/** One address in both interfaces (#156), so the server reads the choice. */
export default async function RegisterPage() {
  const ui = chosen((await cookies()).get(UI_COOKIE)?.value);
  return ui === 'classic' ? <ClassicRegister /> : <OfficeRegister />;
}
