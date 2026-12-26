'use client';

import { usePathname } from 'next/navigation';
import React from 'react';
import { switchAddress, type Ui } from '@/lib/ui';

/**
 * A link to the same page in the other interface (#158).
 *
 * A plain link on purpose: Next's `Link` fetches pages ahead of a click,
 * which here would change the choice without one.
 */
export default function InterfaceSwitch({
  to,
  className,
  children,
}: {
  to: Ui;
  className?: string;
  children?: React.ReactNode;
}) {
  const path = usePathname() ?? '/';
  return (
    <a href={switchAddress(to, path)} className={className}>
      {children ?? (to === 'classic' ? 'Classic view' : 'Office view')}
    </a>
  );
}
