import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { useReducedMotion } from '@/hooks/useReducedMotion';
import ChartTable from './ChartTable';

afterEach(cleanup);

function setOpen(open: boolean) {
  const details = screen.getByText(/^Show as a table/).closest('details') as HTMLDetailsElement;
  details.open = open;
  // jsdom may send this event by itself too; a second one changes nothing.
  fireEvent(details, new Event('toggle'));
}

describe('ChartTable', () => {
  const table = (
    <ChartTable
      title="Growth"
      columns={['Measure', 'Value']}
      rows={[
        ['Revenue', '8.00%'],
        ['EPS', '13.00%'],
      ]}
    />
  );

  it('adds its rows only while it is open', () => {
    render(table);
    expect(screen.queryByRole('table', { hidden: true })).toBeNull();
    setOpen(true);
    expect(screen.getAllByRole('row')).toHaveLength(3);
    setOpen(false);
    expect(screen.queryByRole('table', { hidden: true })).toBeNull();
  });

  it('names the table, its columns and its rows, and can be scrolled by keyboard', () => {
    render(table);
    setOpen(true);
    const found = within(screen.getByRole('table', { name: 'Growth' }));
    expect(found.getAllByRole('columnheader').map((h) => h.textContent)).toEqual([
      'Measure', 'Value',
    ]);
    expect(found.getAllByRole('rowheader').map((h) => h.textContent)).toEqual(['Revenue', 'EPS']);
    expect(found.getAllByRole('cell').map((c) => c.textContent)).toEqual(['8.00%', '13.00%']);
    expect(screen.getByRole('region', { name: 'Growth table' }).tabIndex).toBe(0);
  });

  it('says which table each control opens', () => {
    render(table);
    expect(screen.getByText(/^Show as a table/).textContent).toBe('Show as a table: Growth');
  });
});

describe('useReducedMotion', () => {
  const seen: boolean[] = [];
  function Probe() {
    seen.push(useReducedMotion());
    return null;
  }

  function device(matches: boolean) {
    const media = {
      matches,
      listeners: new Set<() => void>(),
      addEventListener: (_type: string, listener: () => void) => media.listeners.add(listener),
      removeEventListener: (_type: string, listener: () => void) =>
        media.listeners.delete(listener),
    };
    vi.stubGlobal('matchMedia', () => media);
    seen.length = 0;
    return media;
  }

  it('is known the first time something is drawn, before an animation can start', () => {
    device(true);
    render(<Probe />);
    expect(seen[0]).toBe(true);
  });

  it('follows a change, and stops listening when it is removed', () => {
    const media = device(false);
    const { unmount } = render(<Probe />);
    expect(seen.at(-1)).toBe(false);
    media.matches = true;
    act(() => media.listeners.forEach((listener) => listener()));
    expect(seen.at(-1)).toBe(true);
    unmount();
    expect(media.listeners.size).toBe(0);
  });

  it('is false where the browser cannot say', () => {
    vi.stubGlobal('matchMedia', undefined);
    seen.length = 0;
    render(<Probe />);
    expect(seen).not.toContain(true);
  });
});
