/**
 * The portal's sign-in. The access token stays in memory only. The refresh token is an HttpOnly cookie this code cannot
 * read. Reusing an old refresh token ends every session, so a refresh runs once at a time, also across browser tabs.
 */
import { createApiClient, type ApiErrorBody, type PortalSession } from '@humantwin/api-client';

export type ApiFailure = Error & { status?: number; code?: string };

let token: string | null = null;
let current: PortalSession | null = null;
let refreshing: Promise<boolean> | null = null;
const listeners = new Set<() => void>();

const origin = window.location.origin;
const open = createApiClient(origin, (...a) => fetch(...a)); // sign-in and refresh: no token, no retry

export const getSession = () => current;
export function onSession(fn: () => void) {
  listeners.add(fn);
  return () => void listeners.delete(fn);
}
export function setSession(s: PortalSession | null) {
  current = s;
  token = s?.access_token ?? null;
  listeners.forEach((fn) => fn());
}

async function refreshNow(): Promise<boolean> {
  const { data, response } = await open.POST('/api/v1/dietitian/refresh');
  if (data) setSession(data);
  else if (response.status === 401 || response.status === 403) setSession(null);
  return !!data;
}

export function refresh(): Promise<boolean> {
  refreshing ??= (
    navigator.locks ? navigator.locks.request('humantwin-portal-refresh', refreshNow) : refreshNow()
  ).finally(() => {
    refreshing = null;
  });
  return refreshing;
}

/** Adds the token. After a 401 it refreshes once and repeats the same request, with the same Idempotency-Key. */
export async function authorisedFetch(input: RequestInfo | URL, init?: RequestInit): Promise<Response> {
  const request = new Request(input, init);
  const send = (r: Request) => {
    if (token) r.headers.set('Authorization', `Bearer ${token}`);
    return fetch(r);
  };
  const again = request.clone();
  const used = token;
  const response = await send(request);
  if (response.status !== 401) return response;
  const fresh = token !== used ? !!token : await refresh();
  return fresh ? send(again) : response;
}

export const api = createApiClient(origin, authorisedFetch as typeof fetch);

export function unwrap<T>(result: { data?: T; error?: unknown; response: Response }): T {
  if (result.error !== undefined || !result.response.ok) {
    const body = result.error as Partial<ApiErrorBody> | undefined;
    const err: ApiFailure = new Error(
      typeof body?.message === 'string' ? body.message : 'The server did not answer as expected. Try again.',
    );
    err.status = result.response.status;
    err.code = body?.code;
    throw err;
  }
  return result.data as T;
}

export async function signIn(email: string, password: string) {
  setSession(unwrap(await open.POST('/api/v1/dietitian/login', { body: { email, password } })));
}

export async function signUp(body: { name: string; email: string; password: string; license_number: string }) {
  setSession(unwrap(await open.POST('/api/v1/dietitian/register', { body })));
}

export async function signOut() {
  const { response } = await api.POST('/api/v1/dietitian/logout');
  if (!response.ok && response.status !== 401) throw new Error('Signing out did not reach the server. Try again.');
  setSession(null);
}
