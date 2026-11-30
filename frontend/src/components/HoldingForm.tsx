'use client';

import React, { useId, useState } from 'react';
import { localToday } from '@/lib/dates';
import type { Holding, HoldingCreate, HoldingUpdate } from '@/types';

type Props = {
  saving: boolean;
  onCancel: () => void;
} & (
  | { holding?: undefined; onSave: (body: HoldingCreate) => void }
  | { holding: Holding; onSave: (body: HoldingUpdate) => void }
);

/** Adds a holding, or changes the one it is given. */
export default function HoldingForm(props: Props) {
  const { holding, saving, onCancel } = props;
  const id = useId();
  const [ticker, setTicker] = useState('');
  const [quantity, setQuantity] = useState(holding ? String(holding.quantity) : '');
  const [cost, setCost] = useState(holding ? String(holding.cost_per_share) : '');
  const [openedOn, setOpenedOn] = useState(holding?.opened_on ?? '');
  const [notes, setNotes] = useState(holding?.notes ?? '');
  // Empty even when there is a price: the one shown may be from the ratings page.
  const [price, setPrice] = useState('');
  const [pricedOn, setPricedOn] = useState(localToday);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    const body = {
      quantity: Number(quantity),
      cost_per_share: Number(cost),
      opened_on: openedOn || null,
      notes: notes.trim() || null,
      // Left out when empty, so that editing keeps the price there is.
      ...(price ? { price: Number(price), priced_on: pricedOn } : {}),
    };
    if (props.holding) props.onSave(body);
    else props.onSave({ ticker: ticker.trim(), ...body });
  };

  const field = (
    name: string,
    label: string,
    value: string,
    onChange: (value: string) => void,
    attributes: React.InputHTMLAttributes<HTMLInputElement>
  ) => (
    <div>
      <label htmlFor={`${id}-${name}`} className="text-sm text-gray-300">
        {label}
      </label>
      <input
        id={`${id}-${name}`}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="input-field mt-1 text-white [color-scheme:dark]"
        {...attributes}
      />
    </div>
  );
  const amount = { type: 'number', inputMode: 'decimal', step: 'any' } as const;

  return (
    <form onSubmit={submit} className="space-y-4">
      <div className="grid sm:grid-cols-2 gap-4">
        {!holding &&
          field('ticker', 'Ticker', ticker, setTicker, {
            required: true,
            maxLength: 10,
            placeholder: 'Such as AAPL',
          })}
        {field('quantity', 'Number of shares', quantity, setQuantity, {
          ...amount,
          required: true,
        })}
        {field('cost', 'Average cost per share (USD)', cost, setCost, {
          ...amount,
          required: true,
          min: 0,
        })}
        {field('opened', 'Bought on (optional)', openedOn, setOpenedOn, {
          type: 'date',
          max: localToday(),
        })}
        {field(
          'price',
          holding ? 'New price (USD, optional)' : 'Price now (USD, optional)',
          price,
          setPrice,
          amount
        )}
        {field('priced', 'Date of the price (last 30 days)', pricedOn, setPricedOn, {
          type: 'date',
          max: localToday(),
          required: !!price,
        })}
        {field('notes', 'Notes (optional)', notes, setNotes, { maxLength: 500 })}
      </div>
      <div className="flex flex-wrap gap-3">
        <button
          type="submit"
          disabled={saving}
          className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white font-medium px-5 py-3 rounded-xl transition"
        >
          {saving ? 'Saving…' : holding ? 'Save changes' : 'Add holding'}
        </button>
        <button
          type="button"
          onClick={onCancel}
          className="border border-white/10 hover:bg-white/5 text-gray-200 px-5 py-3 rounded-xl transition"
        >
          Cancel
        </button>
      </div>
    </form>
  );
}
