'use client';

import React, { createContext, useCallback, useContext, useEffect, useRef, useState } from 'react';
import { useRouter } from 'next/navigation';
import api, { endSession } from '@/lib/api';
import { isSignInRefused } from '@/lib/errors';
import type { AuthContextType, User } from '@/types';

// Long enough to cover the few seconds a deploy takes to switch over.
const RETRY_DELAYS_MS = [1000, 3000];

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export const AuthProvider = ({ children }: { children: React.ReactNode }) => {
  const [token, setToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isUnavailable, setIsUnavailable] = useState(false);
  const router = useRouter();

  // Only the newest check of who is signed in may change anything. An older
  // one finishing first would end the loading state while it is still running.
  const latestCheck = useRef(0);

  /** Forgets the sign-in in this browser only. */
  const forget = useCallback(() => {
    latestCheck.current += 1;
    setToken(null);
    setUser(null);
    setIsUnavailable(false);
    setIsLoading(false);
    localStorage.removeItem('token');
    localStorage.removeItem('refresh_token');
    router.push('/login');
  }, [router]);

  const logout = useCallback(() => {
    endSession(); // first, because it needs the token that is about to go
    forget();
  }, [forget]);

  const fetchUser = useCallback(async (authToken: string) => {
    const check = ++latestCheck.current;
    const isLatest = () => check === latestCheck.current;
    setIsLoading(true);
    setIsUnavailable(false);

    for (let attempt = 0; isLatest(); attempt += 1) {
      try {
        const response = await api.get<User>('/auth/me', {
          headers: { Authorization: `Bearer ${authToken}` },
        });
        if (!isLatest()) return;
        setUser(response.data);
        setIsLoading(false);
        return;
      } catch (err) {
        if (!isLatest()) return;
        if (isSignInRefused(err)) {
          forget(); // the server has already refused it
          return;
        }
        if (attempt >= RETRY_DELAYS_MS.length) {
          // Nobody refused the sign-in, so keep the tokens.
          setIsUnavailable(true);
          setIsLoading(false);
          return;
        }
        await new Promise((resolve) => setTimeout(resolve, RETRY_DELAYS_MS[attempt]));
      }
    }
  }, [forget]);

  // Restore the session from localStorage, on mount or when asked to try again.
  const restore = useCallback(() => {
    const storedToken = localStorage.getItem('token');
    if (storedToken) {
      setToken(storedToken);
      fetchUser(storedToken);
    } else {
      setIsUnavailable(false);
      setIsLoading(false);
    }
  }, [fetchUser]);

  useEffect(() => {
    restore();
  }, [restore]);

  const login = useCallback(
    async (newToken: string, refreshToken?: string) => {
      setToken(newToken);
      localStorage.setItem('token', newToken);
      if (refreshToken) {
        localStorage.setItem('refresh_token', refreshToken);
      }
      await fetchUser(newToken);
      router.push('/dashboard');
    },
    [fetchUser, router]
  );

  const isAuthenticated = !!token && !!user;

  return (
    <AuthContext.Provider
      value={{
        token,
        user,
        login,
        logout,
        forget,
        isAuthenticated,
        isLoading,
        isUnavailable,
        retry: restore,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
};

export const useAuth = (): AuthContextType => {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
};
