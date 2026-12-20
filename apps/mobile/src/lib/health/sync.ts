/** When to import, and the user's choice. The choice is kept per account on this phone and can be switched off. */
import type { HealthImportResult } from '@humantwin/api-client';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { newIdempotencyKey } from '@humantwin/api-client';
import * as SecureStore from 'expo-secure-store';
import { useEffect } from 'react';
import { AppState, Platform } from 'react-native';

import { api, unwrap } from '../api';
import { useAuth } from '../auth';
import { useRefreshAfterChange } from '../queries';
import { healthSource } from './source';
import type { HealthSource, Sample } from './types';

export type HealthState = { on: boolean; lastSync: string | null };
const OFF: HealthState = { on: false, lastSync: null };
const FIRST_DAYS = 30; // Health Connect shares up to 30 days from before the permission
const LATER_DAYS = 7; // a watch may deliver a few days late
const EVERY_MS = 60 * 60 * 1000;
const CHUNK = 500;

const key = (userId: string) => `health.${userId}`;

export async function loadHealth(userId: string): Promise<HealthState> {
  if (Platform.OS === 'web') return OFF;
  try {
    return { ...OFF, ...JSON.parse((await SecureStore.getItemAsync(key(userId))) ?? '{}') };
  } catch {
    return OFF;
  }
}
export const saveHealth = (userId: string, s: HealthState) => SecureStore.setItemAsync(key(userId), JSON.stringify(s));

/** After the account is deleted: this phone forgets that it was connected. */
export async function forgetHealth(userId: string) {
  if (Platform.OS !== 'web') await SecureStore.deleteItemAsync(key(userId));
}

export function windowStart(state: HealthState, now: Date): Date {
  const days = state.lastSync ? LATER_DAYS : FIRST_DAYS;
  const gap = state.lastSync ? Math.ceil((now.getTime() - Date.parse(state.lastSync)) / 86_400_000) : 0;
  return new Date(now.getFullYear(), now.getMonth(), now.getDate() - Math.min(FIRST_DAYS, Math.max(days, gap + 1)) + 1);
}

export const isDue = (s: HealthState, now: Date) =>
  s.on && (!s.lastSync || now.getTime() - Date.parse(s.lastSync) >= EVERY_MS);

async function send(platform: HealthSource['platform'], samples: Sample[]): Promise<HealthImportResult> {
  const sum: HealthImportResult = { twin_version: null, added: 0, updated: 0, unchanged: 0, kept_yours: 0 };
  for (let i = 0; i < samples.length; i += CHUNK) {
    const r = unwrap(
      await api.POST('/api/v1/health-import', {
        body: { platform, samples: samples.slice(i, i + CHUNK) },
        params: { header: { 'Idempotency-Key': newIdempotencyKey() } },
      }),
    );
    sum.twin_version = r.twin_version ?? sum.twin_version;
    for (const k of ['added', 'updated', 'unchanged', 'kept_yours'] as const) sum[k] += r[k];
  }
  return sum;
}

let running: Promise<HealthImportResult> | null = null;

/** Read the phone and send it. Two calls at once share one run. */
export function syncHealth(source: HealthSource, userId: string): Promise<HealthImportResult> {
  running ??= (async () => {
    const now = new Date();
    const result = await send(source.platform, await source.read(windowStart(await loadHealth(userId), now), now));
    await saveHealth(userId, { on: true, lastSync: now.toISOString() });
    return result;
  })().finally(() => {
    running = null;
  });
  return running;
}

const healthKey = (userId: string | undefined) => ['phone-health', userId] as const;

export function useHealthState() {
  const { user } = useAuth();
  return useQuery({
    queryKey: healthKey(user?.user_id),
    enabled: !!user,
    queryFn: async () => ({
      ...(await loadHealth(user!.user_id)),
      status: healthSource ? await healthSource.status() : ('unsupported' as const),
    }),
  });
}

/** Imports when the app opens or returns to the front, at most once an hour, and only after the user turned it on. */
export function useAutoHealthSync() {
  const { user } = useAuth();
  const qc = useQueryClient();
  const refresh = useRefreshAfterChange();
  useEffect(() => {
    const source = healthSource;
    const id = user?.user_id;
    if (!source || !id) return;
    const check = async () => {
      try {
        if (!isDue(await loadHealth(id), new Date()) || (await source.status()) !== 'ready') return;
        const r = await syncHealth(source, id);
        if (r.twin_version) await refresh();
        await qc.invalidateQueries({ queryKey: healthKey(id) });
      } catch {
        // Offline or not allowed any more: the screen shows the last import, and the next opening tries again
      }
    };
    void check();
    const sub = AppState.addEventListener('change', (s) => {
      if (s === 'active') void check();
    });
    return () => sub.remove();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [user?.user_id]);
}
