'use client';

import React, { useId, useLayoutEffect, useRef } from 'react';
import PixelText from './PixelText';
import styles from './office.module.css';

/**
 * A retro window. The browser's own dialog keeps the keyboard inside it,
 * closes it with Escape, and goes back to what opened it.
 */
export default function OfficeWindow({
  title,
  wide = false,
  onClose,
  children,
}: {
  title: string;
  wide?: boolean;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  // Before the window leaves the page, or the browser could not go back to
  // what opened it. It is only ever opened in the browser, not on the server.
  useLayoutEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    dialog.showModal();
    return () => dialog.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      className={`${styles.window} ${wide ? styles.windowWide : ''}`}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
      // Only the space around the window is the dialog itself.
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className={styles.windowInside}>
        <div className={styles.titleBar}>
          <h2 id={titleId} className={styles.windowTitle}>
            <PixelText text={title} size={2} />
          </h2>
          <button type="button" className={styles.close} onClick={onClose} aria-label="Close">
            <span aria-hidden="true">X</span>
          </button>
        </div>
        <div className={styles.windowBody} tabIndex={0} role="group" aria-labelledby={titleId}>
          {children}
        </div>
      </div>
    </dialog>
  );
}
