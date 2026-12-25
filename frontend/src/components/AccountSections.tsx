'use client';

import { usePathname } from 'next/navigation';
import React, { useId, useState } from 'react';
import api, { replaceTokens } from '@/lib/api';
import { localToday } from '@/lib/dates';
import { getErrorMessage } from '@/lib/errors';
import { useAuth } from '@/hooks/useAuth';
import DeleteAccount from '@/components/DeleteAccount';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import SubscriptionCard from '@/components/SubscriptionCard';
import type { PasswordChange } from '@/types';

function PasswordForm() {
  const id = useId();
  const [current, setCurrent] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [changed, setChanged] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError('');
    setChanged(false);
    if (password !== confirm) {
      setError('The new passwords do not match.');
      return;
    }
    setSaving(true);
    try {
      const body: PasswordChange = { current_password: current, new_password: password };
      await replaceTokens('/auth/change-password', body);
      setCurrent('');
      setPassword('');
      setConfirm('');
      setChanged(true);
    } catch (err) {
      setError(getErrorMessage(err, 'Your password could not be changed.'));
    } finally {
      setSaving(false);
    }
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
        type="password"
        required
        disabled={saving}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="input-field mt-1 text-white"
        {...attributes}
      />
    </div>
  );
  const rules = `${id}-rules`;

  return (
    <form onSubmit={submit} className="space-y-4 max-w-md">
      {field('current', 'Current password', current, setCurrent, {
        autoComplete: 'current-password',
      })}
      {field('new', 'New password', password, setPassword, {
        autoComplete: 'new-password',
        minLength: 8,
        'aria-describedby': rules,
      })}
      <p id={rules} className="text-sm text-gray-400">
        At least 8 characters, with an uppercase letter, a lowercase letter and a digit.
      </p>
      {field('confirm', 'New password again', confirm, setConfirm, {
        autoComplete: 'new-password',
      })}
      {error && (
        <p role="alert" className="text-red-300 text-sm">
          {error}
        </p>
      )}
      {changed && (
        <p role="status" className="text-emerald-300 text-sm">
          Your password has been changed. You are still signed in here, and signed out everywhere
          else.
        </p>
      )}
      <button
        type="submit"
        disabled={saving}
        className="bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white font-medium px-5 py-3 rounded-xl transition"
      >
        {saving ? 'Changing…' : 'Change password'}
      </button>
    </form>
  );
}

// A large file can take longer than the usual 30 seconds.
const DOWNLOAD_TIMEOUT_MS = 5 * 60 * 1000;

function DownloadData() {
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');
  const [done, setDone] = useState(false);

  const download = async () => {
    setWorking(true);
    setError('');
    setDone(false);
    try {
      // Not a plain link, which could not send the sign-in token.
      const { data } = await api.get<Blob>('/auth/export', {
        responseType: 'blob',
        timeout: DOWNLOAD_TIMEOUT_MS,
      });
      const url = URL.createObjectURL(data);
      const link = document.createElement('a');
      link.href = url;
      link.download = `stockanalyzer-data-${localToday()}.json`;
      link.click();
      // Not at once: the browser may not have started reading it.
      setTimeout(() => URL.revokeObjectURL(url), 60_000);
      setDone(true);
    } catch {
      // Its message would be inside a file, not text that can be shown.
      setError('Your data could not be downloaded. Please try again.');
    } finally {
      setWorking(false);
    }
  };

  return (
    <>
      <p className="text-gray-400 text-sm mb-4">
        One file with your account details, portfolio, the prices you entered and their calls,
        analyses, reports, watchlist and alerts. Passwords are never in it. It is a JSON file, which
        other programs can read. Keep it somewhere private, because it shows what you own.
      </p>
      {error && (
        <p role="alert" className="text-red-300 text-sm mb-4">
          {error}
        </p>
      )}
      {done && (
        <p role="status" className="text-emerald-300 text-sm mb-4">
          Your data is ready. Your browser is saving the file.
        </p>
      )}
      <button
        onClick={download}
        disabled={working}
        className="border border-white/10 hover:bg-white/5 disabled:opacity-50 text-gray-200 px-5 py-3 rounded-xl transition"
      >
        {working ? 'Preparing…' : 'Download my data'}
      </button>
    </>
  );
}

function SignOutEverywhere() {
  const { forget } = useAuth();
  const [working, setWorking] = useState(false);
  const [error, setError] = useState('');

  const signOut = async () => {
    if (!window.confirm('Sign out of all devices, including this one?')) return;
    setWorking(true);
    setError('');
    try {
      await api.post('/auth/sign-out-everywhere');
      forget();
    } catch (err) {
      setError(getErrorMessage(err, 'You could not be signed out of all devices.'));
      setWorking(false);
    }
  };

  return (
    <>
      <p className="text-gray-400 text-sm mb-4">
        This includes the one you are using now. It also cancels any password reset links. Your
        password does not change, so change it above if someone else may know it.
      </p>
      {error && (
        <p role="alert" className="text-red-300 text-sm mb-4">
          {error}
        </p>
      )}
      <button
        onClick={signOut}
        disabled={working}
        className="border border-white/10 hover:bg-white/5 disabled:opacity-50 text-gray-200 px-5 py-3 rounded-xl transition"
      >
        {working ? 'Signing out…' : 'Sign out of all devices'}
      </button>
    </>
  );
}

/**
 * Everything on the account page, for classic and the office alike. It stays
 * plain, with every warning and confirmation.
 */
export function SignedInAs({ className = '' }: { className?: string }) {
  const { user } = useAuth();
  const classes = ['text-gray-400', className, 'break-words'].filter(Boolean).join(' ');
  return <p className={classes}>Signed in as {user?.email}</p>;
}

/** Which interface this browser shows, and the way to the other (#158). */
function ChooseInterface() {
  const inOffice = usePathname()?.startsWith('/office') ?? false;
  return (
    <>
      <p className="text-gray-400 text-sm mb-4">
        This browser shows the {inOffice ? 'office' : 'classic interface'}. Both have the same
        reports, data and account. Changing it keeps you signed in, and other browsers keep their
        own choice.
      </p>
      <InterfaceSwitch
        to={inOffice ? 'classic' : 'office'}
        className="inline-block border border-white/10 hover:bg-white/5 text-gray-200 px-5 py-3 rounded-xl transition"
      >
        {inOffice ? 'Use the classic interface' : 'Use the office'}
      </InterfaceSwitch>
    </>
  );
}

export default function AccountSections() {
  return (
    <>
      <section className="glass-card p-6">
        <h2 className="text-xl font-semibold mb-2">Your plan</h2>
        <SubscriptionCard />
      </section>
      <section className="glass-card p-6">
        <h2 className="text-xl font-semibold mb-2">Interface</h2>
        <ChooseInterface />
      </section>
      <section className="glass-card p-6">
        <h2 className="text-xl font-semibold mb-4">Change your password</h2>
        <PasswordForm />
      </section>
      <section className="glass-card p-6">
        <h2 className="text-xl font-semibold mb-2">Sign out of all devices</h2>
        <SignOutEverywhere />
      </section>
      <section className="glass-card p-6">
        <h2 className="text-xl font-semibold mb-2">Download your data</h2>
        <DownloadData />
      </section>
      <section className="glass-card p-6">
        <h2 className="text-xl font-semibold mb-2">Delete your account</h2>
        <DeleteAccount />
      </section>
    </>
  );
}
