import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi, type Mock } from 'vitest';
import api from '@/lib/api';
import ScenarioCard from './ScenarioCard';

const DEFAULTS = {
  discount_rate: 0.09, growth: 0.073456, terminal_growth: 0.025, margin: 0.234117,
};
const answer = (changes = {}) => ({
  data: { value: 149.42, reason: null, warnings: [], defaults: DEFAULTS, ...changes },
});

let get: Mock;
const settle = () => act(async () => {});
const input = (label: RegExp) => screen.getByLabelText(label) as HTMLInputElement;
const type = (label: RegExp, value: string) =>
  fireEvent.change(input(label), { target: { value } });
const press = async (name: string) => {
  fireEvent.click(screen.getByRole('button', { name }));
  await settle();
};
const sent = () => get.mock.calls.map((call: unknown[]) => (call[1] as { params: object }).params);

async function open(price?: number) {
  render(<ScenarioCard ticker="BRK-B" currency="USD" price={price} />);
  await press('Try your own assumptions');
}

beforeEach(() => {
  get = vi.spyOn(api, 'get').mockResolvedValue(answer()) as unknown as Mock;
});
afterEach(cleanup);

describe('ScenarioCard', () => {
  it('asks for nothing until it is opened, and once after that', async () => {
    render(<ScenarioCard ticker="BRK-B" />);
    await settle();
    expect(get).not.toHaveBeenCalled();
    for (let i = 0; i < 3; i += 1) await press('Try your own assumptions');
    expect(get).toHaveBeenCalledTimes(1);
    expect(get.mock.calls[0][0]).toBe('/ratings/BRK-B/scenario');
  });

  it('shows the usual assumptions as percentages', async () => {
    await open();
    expect(input(/^Discount rate/).value).toBe('9');
    expect(input(/^Growth/).value).toBe('7.35');
    expect(input(/^Long-term growth/).value).toBe('2.5');
    expect(input(/^Cash flow margin/).value).toBe('23.41');
    expect(screen.getByText(/USD 149\.42/)).toBeTruthy();
  });

  it('sends only what was changed, as fractions, and never the price', async () => {
    await open(123.45);
    await press('Calculate');
    type(/^Growth/, '12');
    expect(get).toHaveBeenCalledTimes(2); // not as someone types
    await press('Calculate');
    expect(sent()).toEqual([{}, {}, { growth: 0.12 }]);
    expect(JSON.stringify(get.mock.calls)).not.toContain('123.45');
  });

  it('says when the value is not for what is in the boxes', async () => {
    await open();
    type(/^Growth/, '12');
    expect(screen.getByText(/Press Calculate to update/)).toBeTruthy();
    await press('Calculate');
    expect(screen.queryByText(/Press Calculate to update/)).toBeNull();
  });

  it('says so too when a box changes while the value is being worked out', async () => {
    await open();
    let finish!: (value: unknown) => void;
    get.mockReturnValueOnce(new Promise((resolve) => (finish = resolve)));
    type(/^Growth/, '12');
    fireEvent.click(screen.getByRole('button', { name: 'Calculate' }));
    type(/^Growth/, '15');
    await act(async () => finish(answer({ value: 200 })));
    expect(screen.getByText(/USD 200\.00/)).toBeTruthy();
    expect(screen.getByText(/Press Calculate to update/)).toBeTruthy();
  });

  it('shows why assumptions were refused, and keeps them to be corrected', async () => {
    await open();
    get.mockResolvedValue(answer({ value: null, reason: 'Growth must be between.' }));
    type(/^Growth/, '99');
    await press('Calculate');
    expect(screen.getByText('Growth must be between.')).toBeTruthy();
    expect(screen.queryByText(/USD/)).toBeNull();
    expect(input(/^Growth/).value).toBe('99');
  });

  it('goes back to the usual assumptions on reset', async () => {
    await open();
    type(/^Growth/, '12');
    await press('Reset');
    expect(input(/^Growth/).value).toBe('7.35');
    expect(sent()[1]).toEqual({});
  });

  it('shows no boxes for a company that cannot have a value', async () => {
    get.mockResolvedValue(answer({ value: null, reason: 'Negative cash flow.', defaults: null }));
    await open();
    expect(screen.getByText('Negative cash flow.')).toBeTruthy();
    expect(screen.queryByRole('button', { name: 'Calculate' })).toBeNull();
  });

  it('can be tried again after a failure', async () => {
    get.mockRejectedValueOnce(new Error('Network Error'));
    await open();
    expect(screen.getByText('The value could not be worked out.')).toBeTruthy();
    await press('Try again');
    expect(screen.getByText(/USD 149\.42/)).toBeTruthy();
  });

  it.each([
    [100, 'Your price is below this value.'],
    [200, 'Your price is above this value.'],
    [149.42, 'Your price is the same as this value.'],
  ])('compares a price of %d', async (price, text) => {
    await open(price);
    expect(screen.getByText(text)).toBeTruthy();
  });

  it('compares nothing without a price', async () => {
    await open();
    expect(screen.queryByText(/^Your price/)).toBeNull();
  });
});
