/** Sign-in state for the whole app (UC01). Tokens live in SecureStore; screens only see signed in or out. */
import type { User } from '@humantwin/api-client';
import { useQueryClient } from '@tanstack/react-query';
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';

import { api, session, unwrap } from './api';
import { loadTokens } from './tokens';

type Status = 'loading' | 'signedOut' | 'signedIn';
type AuthValue = {
  status: Status;
  user: User | null;
  signIn: (email: string, password: string) => Promise<void>;
  signUp: (name: string, email: string, password: string) => Promise<void>;
  signOut: () => Promise<void>;
  /** Deletes the account on the server for good, then ends the session here. Throws when nothing was deleted. */
  deleteAccount: (password: string) => Promise<void>;
  accountDeleted: boolean; // the sign-in screen says so once
};

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [status, setStatus] = useState<Status>('loading');
  const [user, setUser] = useState<User | null>(null);
  const [accountDeleted, setAccountDeleted] = useState(false);

  const ended = useCallback(() => {
    setUser(null);
    setStatus('signedOut');
    queryClient.clear(); // no personal data stays cached after sign-out
  }, [queryClient]);

  useEffect(() => {
    session.listen(ended);
    let alive = true;
    (async () => {
      const stored = await loadTokens();
      if (!stored) return alive && setStatus('signedOut');
      await session.set(stored);
      const me = await api.GET('/api/v1/auth/me');
      if (!alive) return;
      if (me.data) {
        setUser(me.data);
        setStatus('signedIn');
      } else {
        // An expired access token: one refresh attempt through any protected call, else sign in again.
        const retry = await api.GET('/api/v1/profile');
        if (retry.data) {
          const again = await api.GET('/api/v1/auth/me');
          setUser(again.data ?? null);
          setStatus(again.data ? 'signedIn' : 'signedOut');
        } else {
          await session.set(null);
          setStatus('signedOut');
        }
      }
    })();
    return () => {
      alive = false;
    };
  }, [ended]);

  const accept = useCallback(async (tokens: { access_token: string; refresh_token: string; user: User }) => {
    await session.set({ access: tokens.access_token, refresh: tokens.refresh_token });
    setUser(tokens.user);
    setAccountDeleted(false);
    setStatus('signedIn');
  }, []);

  const value = useMemo<AuthValue>(
    () => ({
      status,
      user,
      signIn: async (email, password) =>
        accept(unwrap(await api.POST('/api/v1/auth/login', { body: { email, password } }))),
      signUp: async (name, email, password) =>
        accept(unwrap(await api.POST('/api/v1/auth/register', { body: { name, email, password } }))),
      signOut: async () => {
        await api.POST('/api/v1/auth/logout').catch(() => undefined); // close the session on the server too
        await session.set(null);
        ended();
      },
      deleteAccount: async (password) => {
        const r = await api.POST('/api/v1/account/delete', { body: { password } });
        if (!r.response.ok) unwrap(r); // throws with the server's message
        await session.set(null);
        setAccountDeleted(true);
        ended();
      },
      accountDeleted,
    }),
    [status, user, accept, ended, accountDeleted],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const value = useContext(AuthContext);
  if (!value) throw new Error('useAuth must be used inside AuthProvider');
  return value;
}
