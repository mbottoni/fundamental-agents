import { readFileSync } from 'node:fs';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import React, { useState } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { PanelState as ClassicPanelState } from '@/components/PageState';
import { Field, Menu, Message, PanelState, Table, Tabs } from '.';

afterEach(cleanup);

const css = readFileSync('src/components/office/kit/kit.module.css', 'utf8');
const colour = (name: string) => css.match(new RegExp(`--${name}: (#[0-9a-f]{6});`))![1];

/** How much two colours differ, as WCAG measures it. */
function contrast(a: string, b: string): number {
  const light = (hex: string) => {
    const [r, g, blue] = [1, 3, 5].map((i) => {
      const part = parseInt(hex.slice(i, i + 2), 16) / 255;
      return part <= 0.04045 ? part / 12.92 : ((part + 0.055) / 1.055) ** 2.4;
    });
    return 0.2126 * r + 0.7152 * g + 0.0722 * blue;
  };
  const [dark, bright] = [light(a), light(b)].sort((x, y) => x - y);
  return (bright + 0.05) / (dark + 0.05);
}

describe('the colours', () => {
  it('measures contrast as WCAG does', () => {
    expect(contrast('#000000', '#ffffff')).toBeCloseTo(21);
    expect(contrast('#777777', '#ffffff')).toBeCloseTo(4.48, 2);
  });

  it.each([
    ['on-page', 'page'], ['title', 'page'], ['text', 'panel'], ['soft', 'panel'],
    ['text', 'shade'], ['on-bar', 'bar'], ['on-button', 'button'], ['on-danger', 'danger'],
    ['text', 'field'], ['soft', 'field'], ['on-notice', 'notice'], ['bad', 'panel'],
    ['info', 'field'], ['good', 'field'], ['warning', 'field'], ['bad', 'field'],
  ])('make %s easy to read on %s', (text, behind) => {
    expect(contrast(colour(text), colour(behind))).toBeGreaterThanOrEqual(4.5);
  });

  it.each([
    ['soft', 'panel'], ['bad', 'panel'], // the edges of fields
    ['edge', 'page'], // the edges of panels and buttons on the page
  ])('make the edge %s clear on %s', (edge, behind) => {
    expect(contrast(colour(edge), colour(behind))).toBeGreaterThanOrEqual(3);
  });
});

describe('Field', () => {
  it('has a name, and its hint and problem are read out with it', () => {
    render(<Field label="Ticker" hint="Such as KO." error="Not found." name="ticker" />);
    const field = screen.getByRole('textbox', { name: 'Ticker' });
    expect(field.getAttribute('name')).toBe('ticker');
    expect(field.getAttribute('aria-invalid')).toBe('true');
    const described = field.getAttribute('aria-describedby')!.split(' ');
    expect(described.map((id) => document.getElementById(id)?.textContent)).toEqual([
      'Such as KO.', 'Not found.',
    ]);
    expect(screen.getByRole('alert').textContent).toBe('Not found.');
  });

  it('does not point to a hint or a problem that is not there', () => {
    render(<Field label="Ticker" />);
    const field = screen.getByRole('textbox');
    expect(field.hasAttribute('aria-describedby')).toBe(false);
    expect(field.hasAttribute('aria-invalid')).toBe(false);
  });
});

it('says what kind a message is in words, and interrupts only for a problem', () => {
  render(
    <>
      <Message kind="good">Saved.</Message>
      <Message kind="bad">Not saved.</Message>
    </>
  );
  expect(screen.getByRole('status').textContent).toBe('Done: Saved.');
  expect(screen.getByRole('alert').textContent).toBe('Problem: Not saved.');
});

describe.each([
  ['the kit', PanelState],
  ['classic', ClassicPanelState],
])('PanelState in %s', (_name, State) => {
  const show = (input: { loading: boolean; error?: string; isEmpty?: boolean }, retry = vi.fn()) => {
    const { container } = render(
      <State {...input} emptyMessage="No reports." onRetry={retry}>
        <p>Loaded.</p>
      </State>
    );
    return container.textContent!;
  };

  it('shows a problem first, with a way to try again', () => {
    const retry = vi.fn();
    const text = show({ loading: true, error: 'It failed.', isEmpty: true }, retry);
    expect(text).toContain('It failed.');
    expect(text).not.toMatch(/Loading|No reports|Loaded/);
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }));
    expect(retry).toHaveBeenCalledTimes(1);
  });

  it('is not empty until it has loaded', () => {
    const text = show({ loading: true, isEmpty: true });
    expect(text).toContain('Loading');
    expect(text).not.toMatch(/No reports|Loaded/);
  });

  it('shows that there is nothing, or what was loaded', () => {
    expect(show({ loading: false, isEmpty: true })).toBe('No reports.');
    expect(show({ loading: false })).toBe('Loaded.');
  });
});

it('names every row and column of a table, and can be scrolled with the keyboard', () => {
  render(
    <Table
      caption="Figures"
      columns={[{ label: 'Year' }, { label: 'Revenue', number: true }]}
      rows={[{ key: 'a', cells: ['2025', '10'] }]}
    />
  );
  expect(screen.getByRole('region', { name: 'Figures' }).tabIndex).toBe(0);
  expect(screen.getAllByRole('columnheader').map((th) => th.textContent)).toEqual([
    'Year', 'Revenue',
  ]);
  expect(screen.getByRole('rowheader').textContent).toBe('2025');
  const [heading, cell] = [screen.getByText('Revenue'), screen.getByText('10')];
  expect(heading.className).toBe(cell.className);
  expect(cell.className).not.toBe('');
});

describe('Tabs', () => {
  function Example() {
    const [selected, select] = useState('a');
    const tabs = ['a', 'b', 'c'].map((id) => ({ id, label: `Tab ${id}`, content: `Part ${id}` }));
    return <Tabs label="Example" tabs={tabs} selected={selected} onSelect={select} />;
  }

  it('moves with the arrow keys, Home and End, and goes round', () => {
    render(<Example />);
    screen.getByRole('tab', { name: 'Tab a' }).focus();
    for (const [key, to] of [
      ['ArrowRight', 'b'], ['ArrowRight', 'c'], ['ArrowRight', 'a'], ['ArrowLeft', 'c'],
      ['Home', 'a'], ['End', 'c'], ['ArrowLeft', 'b'],
    ]) {
      fireEvent.keyDown(document.activeElement!, { key });
      const tab = screen.getByRole('tab', { selected: true });
      expect(tab.textContent).toBe(`Tab ${to}`);
      expect(document.activeElement).toBe(tab);
      const panel = screen.getByRole('tabpanel', { name: `Tab ${to}` });
      expect(panel.textContent).toBe(`Part ${to}`);
      expect(tab.getAttribute('aria-controls')).toBe(panel.id);
      // Only one of them is a stop for the Tab key.
      expect(screen.getAllByRole('tab').filter((one) => one.tabIndex === 0)).toEqual([tab]);
    }
  });

  it('leaves other keys alone', () => {
    render(<Example />);
    const tab = screen.getByRole('tab', { name: 'Tab a' });
    expect(fireEvent.keyDown(tab, { key: 'ArrowDown' })).toBe(true); // not stopped
    expect(screen.getByRole('tab', { selected: true })).toBe(tab);
  });
});

it('marks the menu’s link to this page', () => {
  render(
    <Menu
      label="Menu"
      current="/b"
      links={[{ href: '/a', label: 'A' }, { href: '/b', label: 'B' }]}
    />
  );
  const marked = Array.from(document.querySelectorAll('[aria-current="page"]'));
  expect(marked.map((link) => link.textContent)).toEqual(['B']);
});
