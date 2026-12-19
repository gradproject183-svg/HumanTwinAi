/** Sharing with a dietitian (FR36) and reading a review (FR37). */
import { type ShareIn, type ShareScope } from '@humantwin/api-client';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, unwrap } from './api';
import { keys } from './queries';

const shares = ['sharing'] as const;

export const SCOPES: { value: ShareScope; label: string; detail: string }[] = [
  {
    value: 'profile',
    label: 'Profile',
    detail: 'Age, sex, height, weight, allergies, conditions, food rules, goals and lab results',
  },
  { value: 'meals', label: 'Meals', detail: 'What you logged in the last 30 days, without the photos' },
  { value: 'daily_records', label: 'Daily records', detail: 'Activity, sleep, stress and weight, last 30 days' },
  { value: 'medications', label: 'Medicines', detail: 'The medicines you recorded' },
  {
    value: 'recommendations',
    label: 'Suggestions',
    detail: 'Suggested meals of the last 30 days and their checks, so the dietitian can review them',
  },
];
export const scopeLabel = (s: ShareScope) => SCOPES.find((x) => x.value === s)?.label ?? s;

export function useShares() {
  return useQuery({ queryKey: shares, queryFn: async () => unwrap(await api.GET('/api/v1/sharing')) });
}

export async function lookupDietitian(code: string) {
  return unwrap(await api.POST('/api/v1/sharing/lookup', { body: { share_code: code } }));
}

export function useShare() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async ({ body, key }: { body: ShareIn; key: string }) =>
      unwrap(await api.POST('/api/v1/sharing', { body, params: { header: { 'Idempotency-Key': key } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: shares }),
  });
}

export function useStopSharing() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.POST('/api/v1/sharing/{permission_id}/revoke', { params: { path: { permission_id: id } } })),
    onSuccess: () => qc.invalidateQueries({ queryKey: shares }),
  });
}

/** Kept under the recommendations key, so every refresh of the suggestion refreshes its review too. */
export function useReview(recommendationId: string, enabled: boolean) {
  return useQuery({
    queryKey: [...keys.recommendations, 'review', recommendationId] as const,
    enabled,
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/recommendations/{recommendation_id}/review', {
          params: { path: { recommendation_id: recommendationId } },
        }),
      ),
  });
}
