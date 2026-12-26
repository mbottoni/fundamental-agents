import { cookies } from 'next/headers';
import React from 'react';
import ClassicForgotPassword from '@/components/auth/ClassicForgotPassword';
import { OfficeForgotPassword } from '@/components/office/room/OfficeSignIn';
import { chosen, UI_COOKIE } from '@/lib/ui';

/** One address in both interfaces (#156), so the server reads the choice. */
export default async function ForgotPasswordPage() {
  const ui = chosen((await cookies()).get(UI_COOKIE)?.value);
  return ui === 'classic' ? <ClassicForgotPassword /> : <OfficeForgotPassword />;
}
