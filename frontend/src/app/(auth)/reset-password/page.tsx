import { cookies } from 'next/headers';
import React, { Suspense } from 'react';
import ClassicResetPassword from '@/components/auth/ClassicResetPassword';
import { LoadingPage } from '@/components/PageState';
import { OfficeResetPassword } from '@/components/office/room/OfficeSignIn';
import { chosen, UI_COOKIE } from '@/lib/ui';

/** One address in both interfaces (#156), so the server reads the choice. */
export default async function ResetPasswordPage() {
  const ui = chosen((await cookies()).get(UI_COOKIE)?.value);
  return (
    // The link's token is only known in the browser, so Next.js cannot build
    // this part of the page in advance.
    <Suspense fallback={<LoadingPage />}>
      {ui === 'classic' ? <ClassicResetPassword /> : <OfficeResetPassword />}
    </Suspense>
  );
}
