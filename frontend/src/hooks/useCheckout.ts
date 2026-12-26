'use client';

import { useState } from 'react';
import { useAuth } from '@/hooks/useAuth';
import api from '@/lib/api';
import { getErrorMessage } from '@/lib/errors';

/** Starts paying for Premium, for both pricing pages. */
export function useCheckout() {
  const { isAuthenticated } = useAuth();
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState('');

  const checkout = async () => {
    if (!isAuthenticated) {
      setError('Please log in to subscribe.');
      return;
    }
    setIsLoading(true);
    setError('');
    try {
      // The backend returns Stripe's hosted checkout page. Navigating to it
      // needs no Stripe key in this bundle, which would have to be baked in
      // at build time.
      const { data } = await api.post('/stripe/create-checkout-session');
      window.location.assign(data.url);
    } catch (err) {
      setError(getErrorMessage(err, 'Could not initiate checkout. Please try again.'));
      setIsLoading(false);
    }
  };

  return { checkout, isLoading, error };
}
