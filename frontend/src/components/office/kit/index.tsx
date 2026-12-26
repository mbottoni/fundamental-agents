'use client';

/**
 * The office's interface kit. Only for the office: classic pages keep their
 * own styles (#158). Pixel lettering is for short titles. Everything else uses
 * the site's normal font, which is easier to read.
 */
import Link from 'next/link';
import React, { forwardRef, useId, useLayoutEffect, useRef } from 'react';
import { panelState, type PanelInput } from '@/lib/panelState';
import PixelText from '../art/PixelText';
import styles from './kit.module.css';

const join = (...names: (string | false | undefined)[]) => names.filter(Boolean).join(' ');

/** Everything else in the kit has to be inside this, which has the colours. */
export function Kit({ children }: { children: React.ReactNode }) {
  return <div className={styles.kit}>{children}</div>;
}

export function Panel({ className, ...rest }: React.HTMLAttributes<HTMLDivElement>) {
  return <div className={join(styles.panel, className)} {...rest} />;
}

export function Button({
  kind = 'secondary',
  className,
  type = 'button',
  ...rest
}: React.ButtonHTMLAttributes<HTMLButtonElement> & { kind?: 'primary' | 'secondary' | 'danger' }) {
  return <button type={type} className={join(styles.button, styles[kind], className)} {...rest} />;
}

/** A link that looks like a button, for going to another page. */
export function ButtonLink({
  kind = 'secondary',
  className,
  ...rest
}: React.ComponentProps<typeof Link> & { kind?: 'primary' | 'secondary' }) {
  return <Link className={join(styles.button, styles[kind], className)} {...rest} />;
}

/** A field always has a name, and its hint and error are read out with it. */
export const Field = forwardRef<
  HTMLInputElement,
  Omit<React.InputHTMLAttributes<HTMLInputElement>, 'id'> & {
    label: string;
    hint?: string;
    error?: string;
  }
>(function Field({ label, hint, error, className, ...rest }, ref) {
  const id = useId();
  const described = [hint && `${id}-hint`, error && `${id}-error`].filter(Boolean).join(' ');
  return (
    <div className={join(styles.field, className)}>
      <label htmlFor={id}>{label}</label>
      <input
        {...rest}
        ref={ref}
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={described || undefined}
      />
      {hint && (
        <p id={`${id}-hint`} className={styles.hint}>
          {hint}
        </p>
      )}
      {error && (
        <p id={`${id}-error`} role="alert" className={styles.fieldError}>
          {error}
        </p>
      )}
    </div>
  );
});

const MESSAGES = { info: 'Note', good: 'Done', warning: 'Careful', bad: 'Problem' } as const;

/** Its kind is also said in words, so it does not depend on the colour. */
export function Message({
  kind = 'info',
  children,
}: {
  kind?: keyof typeof MESSAGES;
  children: React.ReactNode;
}) {
  return (
    <div role={kind === 'bad' ? 'alert' : 'status'} className={join(styles.message, styles[kind])}>
      <strong>{MESSAGES[kind]}:</strong> {children}
    </div>
  );
}

/** Loading, a problem, nothing to show, or what was loaded. */
export function PanelState({
  emptyMessage = 'Nothing to show.',
  onRetry,
  children,
  ...input
}: PanelInput & {
  emptyMessage?: string;
  onRetry?: () => void;
  children: React.ReactNode;
}) {
  const state = panelState(input);
  if (state === 'ready') return <>{children}</>;
  if (state === 'loading') {
    return (
      <div role="status" className={styles.state}>
        <div className={styles.dots} aria-hidden="true">
          <span />
          <span />
          <span />
        </div>
        Loading…
      </div>
    );
  }
  if (state === 'empty') return <p className={styles.state}>{emptyMessage}</p>;
  return (
    <div className={styles.state}>
      <Message kind="bad">{input.error}</Message>
      {onRetry && <Button onClick={onRetry}>Try again</Button>}
    </div>
  );
}

/** The first column names each row. Columns of numbers line up on the right. */
export function Table({
  caption,
  columns,
  rows,
}: {
  caption: string;
  columns: { label: string; number?: boolean }[];
  rows: { key: string; cells: React.ReactNode[] }[];
}) {
  const id = useId();
  const column = (i: number) => (columns[i].number ? styles.number : undefined);
  return (
    // It can be wider than a phone, and the keyboard has to be able to scroll it.
    <div className={styles.tableScroll} role="region" aria-labelledby={id} tabIndex={0}>
      <table className={styles.table}>
        <caption id={id}>{caption}</caption>
        <thead>
          <tr>
            {columns.map(({ label }, i) => (
              <th key={label} scope="col" className={column(i)}>
                {label}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map(({ key, cells }) => (
            <tr key={key}>
              {cells.map((cell, i) =>
                i === 0 ? (
                  <th key={i} scope="row" className={column(i)}>
                    {cell}
                  </th>
                ) : (
                  <td key={i} className={column(i)}>
                    {cell}
                  </td>
                )
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** One tab stop. The arrow keys, Home and End move between the tabs. */
export function Tabs({
  label,
  tabs,
  selected,
  onSelect,
}: {
  label: string;
  tabs: { id: string; label: string; content: React.ReactNode }[];
  selected: string;
  onSelect: (id: string) => void;
}) {
  const id = useId();
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const at = Math.max(0, tabs.findIndex((tab) => tab.id === selected));

  function move(e: React.KeyboardEvent) {
    const last = tabs.length - 1;
    const to = {
      ArrowRight: at === last ? 0 : at + 1,
      ArrowLeft: at === 0 ? last : at - 1,
      Home: 0,
      End: last,
    }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    onSelect(tabs[to].id);
    buttons.current[to]?.focus();
  }

  return (
    <div>
      <div role="tablist" aria-label={label} className={styles.tabList} onKeyDown={move}>
        {tabs.map((tab, i) => (
          <button
            key={tab.id}
            ref={(button) => {
              buttons.current[i] = button;
            }}
            type="button"
            role="tab"
            id={`${id}-tab-${tab.id}`}
            aria-selected={i === at}
            aria-controls={i === at ? `${id}-panel` : undefined}
            tabIndex={i === at ? 0 : -1}
            className={styles.tab}
            onClick={() => onSelect(tab.id)}
          >
            {tab.label}
          </button>
        ))}
      </div>
      <div
        role="tabpanel"
        id={`${id}-panel`}
        aria-labelledby={`${id}-tab-${tabs[at].id}`}
        tabIndex={0}
        className={styles.tabPanel}
      >
        {tabs[at].content}
      </div>
    </div>
  );
}

/** A list of links that opens and closes. It closes with Escape too. */
export function Menu({
  label,
  links,
  current,
  align = 'left',
  last,
}: {
  label: string;
  links: { href: string; label: string }[];
  current?: string;
  align?: 'left' | 'right';
  /** One more item that is not a page link, such as a plain one. */
  last?: React.ReactNode;
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  const close = () => ref.current?.removeAttribute('open');
  return (
    <nav aria-label={label}>
      <details
        ref={ref}
        className={styles.menu}
        onKeyDown={(e) => {
          if (e.key !== 'Escape' || !ref.current?.open) return;
          close();
          ref.current.querySelector('summary')?.focus();
        }}
        // Not when nothing else takes the focus, such as a click on the menu's
        // own edge, or when the whole browser loses it.
        onBlur={(e) => e.relatedTarget && !e.currentTarget.contains(e.relatedTarget) && close()}
      >
        <summary>{label}</summary>
        <ul className={join(styles.menuItems, styles[align])}>
          {links.map(({ href, label: name }) => (
            <li key={href}>
              <Link
                href={href}
                aria-current={href === current ? 'page' : undefined}
                onClick={close}
              >
                {name}
              </Link>
            </li>
          ))}
          {last && <li>{last}</li>}
        </ul>
      </details>
    </nav>
  );
}

/**
 * A window over the page. The browser's own dialog keeps the keyboard inside
 * it, closes it with Escape, and goes back to what opened it. Show it only
 * while it is open. Keep its title short, because it is in pixel letters.
 */
export function Window({
  title,
  wide,
  onClose,
  children,
}: {
  title: string;
  wide?: boolean;
  onClose: () => void;
  children: React.ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const id = useId();

  // Closed before it leaves the page, or the browser could not go back to what
  // opened it.
  useLayoutEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    return () => dialog?.close();
  }, []);

  return (
    <dialog
      ref={ref}
      aria-labelledby={id}
      className={join(styles.window, wide && styles.wide)}
      onCancel={(e) => {
        // Not from something inside it, such as choosing a file.
        if (e.target !== e.currentTarget) return;
        e.preventDefault();
        onClose();
      }}
      // Only the space around the window is the dialog itself.
      onClick={(e) => e.target === e.currentTarget && onClose()}
    >
      <div className={styles.windowInside}>
        <div className={styles.titleBar}>
          <h2 id={id}>
            <PixelText text={title} size={2} />
          </h2>
          <button type="button" className={styles.close} onClick={onClose} aria-label="Close">
            <span aria-hidden="true">X</span>
          </button>
        </div>
        {/* The keyboard has to be able to scroll a long one. */}
        <div className={styles.windowBody} tabIndex={0} role="group" aria-labelledby={id}>
          {children}
        </div>
      </div>
    </dialog>
  );
}
