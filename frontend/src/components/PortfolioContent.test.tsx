import React from 'react';
import { act, cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { SWRConfig } from 'swr';
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import api from '@/lib/api';
import { localToday } from '@/lib/dates';
import type { Holding, Portfolio } from '@/types';
import PortfolioContent from './PortfolioContent';

vi.mock('@/hooks/useAuth', () => ({ useAuth: () => ({ user: { id: 1 } }) }));

/** With nothing remembered from the test before. */
const page = () => (
  <SWRConfig value={{ provider: () => new Map() }}>
    <PortfolioContent />
  </SWRConfig>
);

const APPLE: Holding = {
  id: 7, ticker: 'AAPL', quantity: 10, cost_per_share: 100, cost: 1000, price: 150,
  priced_on: '2026-06-01', is_current: true, value: 1500, gain: 500, gain_fraction: 0.5,
  weight: 1, call: 'hold', call_on: '2026-05-20', opened_on: '2025-01-02', notes: 'My note',
};
const UNPRICED: Holding = {
  id: 8, ticker: 'KO', quantity: 5, cost_per_share: 120, cost: 600, is_current: false,
};
const portfolio = (holdings: Holding[], summary = {}): { data: Portfolio } => ({
  data: {
    holdings,
    summary: {
      counted: 1, left_out: 0, cost: 1000, value: 1500, gain: 500, gain_fraction: 0.5,
      ...summary,
    },
  },
});

let get: Mock;
let post: Mock;
let patch: Mock;
let remove: Mock;

const settle = () => act(async () => {});
const press = async (name: string) => {
  fireEvent.click(screen.getByRole('button', { name }));
  await settle();
};
const type = (label: RegExp, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });
const card = (ticker: string) =>
  within(screen.getByRole('heading', { name: ticker }).closest('section') as HTMLElement);

async function open(answer = portfolio([APPLE])) {
  get.mockResolvedValue(answer);
  render(page());
  await settle();
}

beforeEach(() => {
  get = vi.spyOn(api, 'get') as unknown as Mock;
  post = vi.spyOn(api, 'post').mockResolvedValue(portfolio([APPLE, UNPRICED])) as unknown as Mock;
  patch = vi.spyOn(api, 'patch').mockResolvedValue(portfolio([APPLE])) as unknown as Mock;
  remove = vi.spyOn(api, 'delete').mockResolvedValue(portfolio([])) as unknown as Mock;
});
afterEach(cleanup);

describe('showing holdings', () => {
  it('shows the value, result, dated price and dated call', async () => {
    await open();
    const apple = card('AAPL');
    expect(apple.getByText('USD 1,500.00')).toBeTruthy();
    expect(apple.getByText('Gain: USD 500.00 (50.0%)')).toBeTruthy();
    expect(apple.getByText('on 2026-06-01')).toBeTruthy();
    expect(apple.getByText('at your price on 2026-05-20')).toBeTruthy();
    expect(apple.getByText('My note')).toBeTruthy();
    expect(apple.getByRole('link', { name: 'AAPL rating' }).getAttribute('href')).toBe(
      '/rating/AAPL'
    );
  });

  it('says "Loss" without a minus sign, and leaves out a missing percentage', async () => {
    await open(portfolio([{ ...APPLE, gain: -20, gain_fraction: null }]));
    expect(card('AAPL').getByText('Loss: USD 20.00')).toBeTruthy();
  });

  it('shows no value or result for a holding with no price', async () => {
    await open(portfolio([APPLE, UNPRICED], { left_out: 1 }));
    const coke = card('KO');
    expect(coke.getByText('None')).toBeTruthy();
    expect(coke.queryByText('Value')).toBeNull();
    expect(coke.queryByText('Result so far')).toBeNull();
    expect(screen.getByText(/1 holding is left out, because it has no price/)).toBeTruthy();
  });

  it('marks a price that is too old, and asks for one when nothing can be added up', async () => {
    await open(
      portfolio([{ ...APPLE, is_current: false, weight: null }], {
        counted: 0, left_out: 1, cost: null, value: null, gain: null, gain_fraction: null,
      })
    );
    expect(screen.getByText(/too old to count/)).toBeTruthy();
    expect(screen.getByText(/Add a price from the last 30 days/)).toBeTruthy();
    expect(screen.queryByText('Share of the total')).toBeNull();
  });

  it('can be tried again after a failure, which is not an empty portfolio', async () => {
    get.mockRejectedValueOnce(new Error('Network Error'));
    render(page());
    await settle();
    expect(screen.getByText('Your portfolio could not be loaded.')).toBeTruthy();
    expect(screen.queryByText(/no holdings yet/)).toBeNull();
    get.mockResolvedValue(portfolio([APPLE]));
    await press('Try again');
    expect(card('AAPL')).toBeTruthy();
  });
});

describe('changing holdings', () => {
  it('adds one, without a price when none is typed in', async () => {
    await open(portfolio([]));
    expect(screen.getByText(/no holdings yet/)).toBeTruthy();
    await press('Add a holding');
    type(/^Ticker/, ' KO ');
    type(/^Number of shares/, '5');
    type(/^Average cost/, '120');
    await press('Add holding');
    expect(post.mock.calls).toEqual([
      ['/portfolio/', {
        ticker: 'KO', quantity: 5, cost_per_share: 120, opened_on: null, notes: null,
      }],
    ]);
    expect(card('KO')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Add holding' })).toBeNull();
  });

  it('sends a price with its date', async () => {
    await open(portfolio([]));
    await press('Add a holding');
    type(/^Ticker/, 'KO');
    type(/^Number of shares/, '5');
    type(/^Average cost/, '0');
    type(/^Price now/, '70.5');
    await press('Add holding');
    expect(post.mock.calls[0][1]).toMatchObject({
      cost_per_share: 0, price: 70.5, priced_on: localToday(),
    });
  });

  it('keeps the price when something else is edited, and uses no ticker in the URL', async () => {
    await open();
    await press('Edit AAPL');
    type(/^Number of shares/, '4');
    type(/^Notes/, '');
    await press('Save changes');
    expect(patch.mock.calls).toEqual([
      ['/portfolio/7', {
        quantity: 4, cost_per_share: 100, opened_on: '2025-01-02', notes: null,
      }],
    ]);
  });

  it('keeps what was typed in when saving fails', async () => {
    await open();
    await press('Edit AAPL');
    type(/^Number of shares/, '4');
    patch.mockRejectedValue({ response: { status: 422, data: { detail: 'Not allowed.' } } });
    await press('Save changes');
    expect(screen.getByRole('alert').textContent).toBe('Not allowed.');
    expect((screen.getByLabelText(/^Number of shares/) as HTMLInputElement).value).toBe('4');
  });

  it('deletes only after asking', async () => {
    await open();
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    await press('Delete AAPL');
    expect(remove).not.toHaveBeenCalled();
    confirm.mockReturnValue(true);
    await press('Delete AAPL');
    expect(remove.mock.calls).toEqual([['/portfolio/7']]);
    expect(screen.getByText(/no holdings yet/)).toBeTruthy();
  });

  it('says when a delete fails, and keeps the holding', async () => {
    await open();
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    remove.mockRejectedValue(new Error('Network Error'));
    await press('Delete AAPL');
    expect(screen.getByRole('alert').textContent).toBe('The change could not be saved.');
    expect(card('AAPL')).toBeTruthy();
  });
});
