'use client';

import React, { useId, useState } from 'react';
import type { AxiosError } from 'axios';
import api, { clearTokens } from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';
import type { AccountDeletion } from '@/types';

// Each subscription is cancelled at Stripe first, which can take a while.
const TIMEOUT_MS = 5 * 60 * 1000;

// Such as a lost answer, or a deploy. It may have worked.
const UNSURE =
  'We could not tell whether your account was deleted. Reload this page to check: if you have to sign in and cannot, it was deleted. If you can still use it, it was not, and you can try again.';

export default function DeleteAccount() {
  const id = useId();
  const [open, setOpen] = useState(false);
  const [password, setPassword] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState('');

  const close = () => {
    setOpen(false);
    setPassword('');
    setError('');
  };

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setDeleting(true);
    setError('');
    try {
      const body: AccountDeletion = { password };
      await api.post('/auth/delete-account', body, { timeout: TIMEOUT_MS });
    } catch (err) {
      const status = (err as AxiosError)?.response?.status;
      // Only the API's own answers say that nothing was deleted. The proxy can
      // send a 502 too, but without a message.
      const known = status === 400 || status === 422 || status === 502;
      setError(known ? getErrorMessage(err, UNSURE) : UNSURE);
      setPassword('');
      setDeleting(false);
      return;
    }
    clearTokens();
    // Loads the site again, so that nothing private stays in this tab's memory.
    window.location.replace('/account-deleted');
  };

  return (
    <div className="space-y-4">
      <div className="text-gray-300 text-sm space-y-2">
        <p>
          <strong className="text-white">This cannot be undone.</strong> It deletes everything we
          store about you, including your portfolio, prices, analyses, reports, watchlist and
          alerts. To keep a copy, download your data first.
        </p>
        <ul className="list-disc pl-5 space-y-1 text-gray-400">
          <li>
            Any subscriptions are cancelled first, and end straight away. There is no automatic
            refund. If Stripe does not confirm every cancellation, your account is not deleted.
          </li>
          <li>Stripe keeps its own payment records.</li>
          <li>
            Copies in our backups are deleted as newer ones replace them, normally within 60 days.
          </li>
        </ul>
      </div>

      {!open ? (
        <button
          onClick={() => setOpen(true)}
          className="border border-red-400/40 hover:bg-red-500/10 text-red-300 px-5 py-3 rounded-xl transition"
        >
          Delete my account
        </button>
      ) : (
        <form onSubmit={submit} className="space-y-4 max-w-md">
          <div>
            <label htmlFor={`${id}-password`} className="text-sm text-gray-300">
              Your password, to confirm
            </label>
            <input
              id={`${id}-password`}
              type="password"
              autoComplete="current-password"
              required
              autoFocus
              disabled={deleting}
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="input-field mt-1 text-white"
            />
          </div>
          {error && (
            <p role="alert" className="text-red-300 text-sm">
              {error}
            </p>
          )}
          {deleting && (
            <p role="status" className="text-gray-300 text-sm">
              Deleting your account. Please keep this page open.
            </p>
          )}
          <div className="flex flex-wrap gap-3">
            <button
              type="submit"
              disabled={deleting}
              className="bg-red-700 hover:bg-red-600 disabled:opacity-50 text-white font-medium px-5 py-3 rounded-xl transition"
            >
              {deleting ? 'Deleting…' : 'Delete permanently'}
            </button>
            <button
              type="button"
              onClick={close}
              disabled={deleting}
              className="border border-white/10 hover:bg-white/5 disabled:opacity-50 text-gray-200 px-5 py-3 rounded-xl transition"
            >
              Keep my account
            </button>
          </div>
        </form>
      )}
    </div>
  );
}
