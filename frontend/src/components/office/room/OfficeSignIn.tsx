'use client';

import Link from 'next/link';
import React from 'react';
import InterfaceSwitch from '@/components/InterfaceSwitch';
import {
  useForgotPasswordForm,
  useLoginForm,
  useRegisterForm,
  useResetPasswordForm,
  useVerifyEmail,
} from '@/hooks/useSignInForms';
import PixelText from '../art/PixelText';
import { Button, ButtonLink, Field, Kit, Message, Panel } from '../kit';

/**
 * Signing in and creating an account in the office (#156). What they do is
 * classic's own (`useSignInForms`). The fields are plain, with the names and
 * `autocomplete` that password managers look for.
 */
function Frame({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <Kit>
      <div className="flex min-h-screen flex-col">
        <header className="mx-auto flex w-full max-w-md flex-wrap items-center justify-between gap-4 px-4 pt-6">
          <Link href="/">
            <PixelText text="StockAnalyzer" size={3} />
          </Link>
          <Link href="/pricing" className="underline underline-offset-4">
            Pricing
          </Link>
        </header>
        <main className="mx-auto w-full max-w-md flex-1 px-4 py-8">
          <Panel>
            <h1 className="mb-6">
              <PixelText text={title} size={3} />
            </h1>
            {children}
          </Panel>
        </main>
        <footer className="mx-auto flex w-full max-w-md justify-end px-4 pb-8">
          <InterfaceSwitch to="classic" className="underline underline-offset-4" />
        </footer>
      </div>
    </Kit>
  );
}

const LINK = 'text-[var(--info)] underline underline-offset-4';

export function OfficeLogin() {
  const { email, setEmail, password, setPassword, error, isSubmitting, handleSubmit } =
    useLoginForm();
  return (
    <Frame title="Sign in">
      {error && (
        <div className="mb-5">
          <Message kind="bad">{error}</Message>
        </div>
      )}
      <form onSubmit={handleSubmit} className="space-y-5">
        <Field
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          required
          disabled={isSubmitting}
        />
        <Field
          label="Password"
          type="password"
          name="password"
          autoComplete="current-password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          required
          disabled={isSubmitting}
        />
        <Button type="submit" kind="primary" disabled={isSubmitting}>
          {isSubmitting ? 'Signing in...' : 'Sign In'}
        </Button>
      </form>
      <p className="mt-6">
        <Link href="/forgot-password" className={`${LINK} inline-block py-0.5`}>
          Forgot your password?
        </Link>
      </p>
      <p className="mt-3">
        Don&apos;t have an account?{' '}
        <Link href="/register" className={LINK}>
          Sign up
        </Link>
      </p>
    </Frame>
  );
}

export function OfficeRegister() {
  const form = useRegisterForm();
  return (
    <Frame title="Sign up">
      {form.error && (
        <div className="mb-5">
          <Message kind="bad">{form.error}</Message>
        </div>
      )}
      {form.mode === 'closed' && (
        <Message>Registration is closed for now. If you already have an account, you can sign in.</Message>
      )}
      {form.mode === 'invite' && (
        <div className="mb-5">
          <Message>
            Registration is by invitation for now. Use the email address you were invited with.
          </Message>
        </div>
      )}
      <form onSubmit={form.handleSubmit} className={form.mode === 'closed' ? 'hidden' : 'space-y-5'}>
        <Field
          label="Email"
          type="email"
          name="email"
          autoComplete="email"
          value={form.email}
          onChange={(e) => form.setEmail(e.target.value)}
          required
          disabled={form.isSubmitting}
        />
        <Field
          label="Password"
          type="password"
          name="password"
          autoComplete="new-password"
          hint="At least 8 characters."
          value={form.password}
          onChange={(e) => form.setPassword(e.target.value)}
          required
          disabled={form.isSubmitting}
        />
        <Field
          label="Confirm Password"
          type="password"
          name="confirm-password"
          autoComplete="new-password"
          value={form.confirmPassword}
          onChange={(e) => form.setConfirmPassword(e.target.value)}
          required
          disabled={form.isSubmitting}
        />
        <Button type="submit" kind="primary" disabled={form.isSubmitting}>
          {form.isSubmitting ? 'Creating account...' : 'Create Account'}
        </Button>
      </form>
      <p className="mt-6">
        Creating an account accepts the{' '}
        <Link href="/terms" className={LINK}>
          terms
        </Link>
        . See also{' '}
        <Link href="/privacy" className={LINK}>
          privacy
        </Link>
        .
      </p>
      <p className="mt-4">
        Already have an account?{' '}
        <Link href="/login" className={LINK}>
          Sign in
        </Link>
      </p>
    </Frame>
  );
}

export function OfficeForgotPassword() {
  const form = useForgotPasswordForm();
  return (
    <Frame title="Reset password">
      {form.error && (
        <div className="mb-5">
          <Message kind="bad">{form.error}</Message>
        </div>
      )}
      {form.sent ? (
        <Message kind="good">
          If an account exists with <strong>{form.email}</strong>, a reset link has been sent.
        </Message>
      ) : (
        <form onSubmit={form.handleSubmit} className="space-y-5">
          <p>Enter the email address of your account.</p>
          <Field
            label="Email"
            type="email"
            name="email"
            autoComplete="email"
            value={form.email}
            onChange={(e) => form.setEmail(e.target.value)}
            required
            disabled={form.isSubmitting}
          />
          <Button type="submit" kind="primary" disabled={form.isSubmitting}>
            {form.isSubmitting ? 'Sending...' : 'Send Reset Link'}
          </Button>
        </form>
      )}
      <p className="mt-6">
        <Link href="/login" className={`${LINK} inline-block py-0.5`}>
          Back to login
        </Link>
      </p>
    </Frame>
  );
}

export function OfficeResetPassword() {
  const form = useResetPasswordForm();
  return (
    <Frame title={form.success ? 'Password reset' : 'New password'}>
      {form.error && (
        <div className="mb-5">
          <Message kind="bad">{form.error}</Message>
        </div>
      )}
      {form.success ? (
        <>
          <Message kind="good">Your password has been reset successfully.</Message>
          <div className="mt-6">
            <ButtonLink href="/login" kind="primary">
              Sign In
            </ButtonLink>
          </div>
        </>
      ) : !form.token ? (
        <>
          <Message kind="bad">Invalid or missing reset token.</Message>
          <p className="mt-6">
            <Link href="/forgot-password" className={`${LINK} inline-block py-0.5`}>
              Request a new reset link
            </Link>
          </p>
        </>
      ) : (
        <form onSubmit={form.handleSubmit} className="space-y-5">
          <Field
            label="New Password"
            type="password"
            name="password"
            autoComplete="new-password"
            hint="At least 8 characters."
            minLength={8}
            value={form.password}
            onChange={(e) => form.setPassword(e.target.value)}
            required
            disabled={form.isSubmitting}
          />
          <Field
            label="Confirm Password"
            type="password"
            name="confirm-password"
            autoComplete="new-password"
            minLength={8}
            value={form.confirm}
            onChange={(e) => form.setConfirm(e.target.value)}
            required
            disabled={form.isSubmitting}
          />
          <Button type="submit" kind="primary" disabled={form.isSubmitting}>
            {form.isSubmitting ? 'Resetting...' : 'Reset Password'}
          </Button>
        </form>
      )}
    </Frame>
  );
}

export function OfficeVerifyEmail() {
  const { status, message } = useVerifyEmail();
  if (status === 'loading') {
    return (
      <Frame title="Email">
        <p role="status">Verifying your email...</p>
      </Frame>
    );
  }
  return (
    <Frame title={status === 'success' ? 'Email Verified!' : 'Verification Failed'}>
      <Message kind={status === 'success' ? 'good' : 'bad'}>{message}</Message>
      <div className="mt-6">
        {status === 'success' ? (
          <ButtonLink href="/office" kind="primary">
            Go to the office
          </ButtonLink>
        ) : (
          <Link href="/login" className={LINK}>
            Back to login
          </Link>
        )}
      </div>
    </Frame>
  );
}
