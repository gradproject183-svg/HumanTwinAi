/** Data hooks. Nothing about a person is kept longer than the screen that shows it. */
import { newIdempotencyKey, type ReviewIn, type ShareScope } from '@humantwin/api-client';
import { QueryClient, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, unwrap, type ApiFailure } from './session';

export const makeQueryClient = () =>
  new QueryClient({
    defaultOptions: {
      queries: {
        staleTime: 0, // ask again each time a screen opens: the person may have stopped sharing
        gcTime: 0,
        retry: (n, e) => n < 2 && ((e as ApiFailure).status ?? 500) >= 500,
      },
    },
  });

export function usePatients() {
  return useQuery({ queryKey: ['patients'], queryFn: async () => unwrap(await api.GET('/api/v1/dietitian/patients')) });
}

export function useRecords(userId: string, scope: ShareScope) {
  return useQuery({
    queryKey: ['records', userId, scope],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/dietitian/patients/{user_id}/records', {
          params: { path: { user_id: userId }, query: { scope } },
        }),
      ),
  });
}

export function useQueue() {
  return useQuery({
    queryKey: ['queue'],
    queryFn: async () => unwrap(await api.GET('/api/v1/dietitian/reviews/queue')),
    refetchInterval: 60_000,
  });
}

export function useRecommendation(id: string) {
  return useQuery({
    queryKey: ['recommendation', id],
    queryFn: async () =>
      unwrap(
        await api.GET('/api/v1/dietitian/recommendations/{recommendation_id}', {
          params: { path: { recommendation_id: id } },
        }),
      ),
  });
}

export function useFoods(enabled: boolean) {
  return useQuery({
    queryKey: ['foods'],
    enabled,
    staleTime: Infinity, // reference data, nothing personal
    queryFn: async () => unwrap(await api.GET('/api/v1/dietitian/foods')),
  });
}

/** One key per review: a retry repeats the same request, a changed review is a new one. */
export function useSendReview(id: string) {
  const qc = useQueryClient();
  const [sent, setSent] = useState({ body: '', key: '' });
  return useMutation({
    mutationFn: async (body: ReviewIn) => {
      const text = JSON.stringify(body);
      const key = sent.body === text ? sent.key : newIdempotencyKey();
      setSent({ body: text, key });
      return unwrap(
        await api.POST('/api/v1/recommendations/{recommendation_id}/review', {
          body,
          params: { path: { recommendation_id: id }, header: { 'Idempotency-Key': key } },
        }),
      );
    },
    onSettled: () => qc.invalidateQueries({ queryKey: ['recommendation', id] }),
  });
}

export function useShareCode() {
  return useQuery({ queryKey: ['code'], queryFn: async () => unwrap(await api.GET('/api/v1/dietitian/share-code')) });
}

export function useNewShareCode() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async () => unwrap(await api.POST('/api/v1/dietitian/share-code/rotate')),
    onSuccess: (data) => qc.setQueryData(['code'], data),
  });
}
