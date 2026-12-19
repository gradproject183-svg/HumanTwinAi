/** Data hooks for the profile, medications and twin. Every change refreshes the profile and the twin. */
import {
  newIdempotencyKey,
  type DailyRecordIn,
  type FeedbackIn,
  type GoalIn,
  type LabIn,
  type MealIn,
  type MealItemIn,
  type PhotoConfirmIn,
  type MedicationIn,
  type ProfileIn,
  type RecommendationAsk,
  type SimulateIn,
} from '@humantwin/api-client';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';

import { api, unwrap } from './api';

export const keys = {
  profile: ['profile'] as const,
  twin: ['twin'] as const,
  versions: ['twin', 'versions'] as const,
  medications: ['medications'] as const,
  medication: (id: string) => ['medications', id] as const,
  allergens: ['allergens'] as const,
  meals: ['meals'] as const,
  mealList: (start: string, end: string) => ['meals', 'list', start, end] as const,
  meal: (id: string) => ['meals', 'one', id] as const,
  days: (start: string, end: string) => ['nutrition', start, end] as const,
  nutrition: ['nutrition'] as const,
  food: (id: string) => ['foods', id] as const,
  preview: (items: MealItemIn[]) => ['preview', JSON.stringify(items)] as const,
  photo: (id: string) => ['photo', id] as const,
  analyzer: ['photo', 'analyzer'] as const,
  recommendations: ['recommendations'] as const,
  records: ['records'] as const,
  progress: ['progress'] as const,
  simulations: ['simulations'] as const,
};

export function useProfile() {
  return useQuery({ queryKey: keys.profile, queryFn: async () => unwrap(await api.GET('/api/v1/profile')) });
}

export function useTwin() {
  return useQuery({ queryKey: keys.twin, queryFn: async () => unwrap(await api.GET('/api/v1/twin')) });
}

export function useTwinVersions() {
  return useQuery({
    queryKey: keys.versions,
    queryFn: async () => unwrap(await api.GET('/api/v1/twin/versions')),
  });
}

export function useAllergenGroups() {
  return useQuery({
    queryKey: keys.allergens,
    queryFn: async () => unwrap(await api.GET('/api/v1/profile/allergens')),
    staleTime: Infinity,
  });
}

export function useMedications() {
  return useQuery({ queryKey: keys.medications, queryFn: async () => unwrap(await api.GET('/api/v1/medications')) });
}

export function useMedication(id: string) {
  return useQuery({
    queryKey: keys.medication(id),
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/medications/{medication_id}', { params: { path: { medication_id: id } } })),
  });
}

export async function lookupMedication(name: string, route: MedicationIn['route'] = 'oral') {
  return unwrap(await api.GET('/api/v1/medications/lookup', { params: { query: { name, route } } }));
}

export function useRefreshAfterChange() {
  const qc = useQueryClient();
  return () =>
    Promise.all([
      qc.invalidateQueries({ queryKey: keys.profile }),
      qc.invalidateQueries({ queryKey: keys.twin }),
      qc.invalidateQueries({ queryKey: keys.medications }),
      qc.invalidateQueries({ queryKey: keys.meals }),
      qc.invalidateQueries({ queryKey: keys.nutrition }),
      qc.invalidateQueries({ queryKey: keys.records }),
      qc.invalidateQueries({ queryKey: keys.progress }),
      qc.invalidateQueries({ queryKey: keys.simulations }), // a new weight is compared with the forecast
      qc.invalidateQueries({ queryKey: keys.recommendations }), // a change can make the last one outdated
    ]);
}

// ---- Foods and meals (INC-02) ----

/** Food search; runs for two or more characters. Results are kept a few minutes (reference data). */
export function useFoodSearch(q: string) {
  return useQuery({
    queryKey: ['foods', 'search', q] as const,
    enabled: q.length >= 2,
    staleTime: 5 * 60 * 1000,
    queryFn: async () => unwrap(await api.GET('/api/v1/foods/search', { params: { query: { q, limit: 15 } } })),
  });
}

export function useFood(id: string | undefined) {
  return useQuery({
    queryKey: keys.food(id ?? ''),
    enabled: !!id,
    staleTime: Infinity, // reference data
    queryFn: async () => unwrap(await api.GET('/api/v1/foods/{food_id}', { params: { path: { food_id: id! } } })),
  });
}

/** Live nutrient preview of the foods being entered (saves nothing). */
export function usePreview(items: MealItemIn[], enabled: boolean) {
  return useQuery({
    queryKey: keys.preview(items),
    enabled: enabled && items.length > 0,
    placeholderData: (previous) => previous,
    queryFn: async () => unwrap(await api.POST('/api/v1/meals/preview', { body: { items } })),
  });
}

export function useMeals(start: string, end: string) {
  return useQuery({
    queryKey: keys.mealList(start, end),
    queryFn: async () => unwrap(await api.GET('/api/v1/meals', { params: { query: { start, end } } })),
  });
}

export function useMeal(id: string) {
  return useQuery({
    queryKey: keys.meal(id),
    queryFn: async () => unwrap(await api.GET('/api/v1/meals/{meal_id}', { params: { path: { meal_id: id } } })),
  });
}

export function useNutritionDays(start: string, end: string) {
  return useQuery({
    queryKey: keys.days(start, end),
    queryFn: async () => unwrap(await api.GET('/api/v1/nutrition/days', { params: { query: { start, end } } })),
  });
}

export function useAddMeal() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ body, key }: { body: MealIn; key: string }) =>
      unwrap(await api.POST('/api/v1/meals', { body, params: { header: { 'Idempotency-Key': key } } })),
    onSuccess: refresh,
  });
}

export function useCorrectMeal() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ id, body, key }: { id: string; body: MealIn; key: string }) =>
      unwrap(
        await api.PUT('/api/v1/meals/{meal_id}', {
          body,
          params: { path: { meal_id: id }, header: { 'Idempotency-Key': key } },
        }),
      ),
    onSuccess: refresh,
  });
}

export function useDeleteMeal() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE('/api/v1/meals/{meal_id}', { params: { path: { meal_id: id } } })),
    onSuccess: refresh,
  });
}

/**
 * One Idempotency-Key per form: a retry of the same submission reuses it, so the server creates the record once
 * (CI02). After a success the key is renewed for the next, different submission.
 */
export function useIdempotencyKey() {
  const [key, setKey] = useState(newIdempotencyKey);
  return { key, renew: () => setKey(newIdempotencyKey()) };
}

export function useSaveProfile() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async (body: ProfileIn) => unwrap(await api.PUT('/api/v1/profile', { body })),
    onSuccess: refresh,
  });
}

export function useAddGoal() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ body, key }: { body: GoalIn; key: string }) =>
      unwrap(await api.POST('/api/v1/profile/goals', { body, params: { header: { 'Idempotency-Key': key } } })),
    onSuccess: refresh,
  });
}

export function useReviseGoal() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: GoalIn }) =>
      unwrap(await api.PUT('/api/v1/profile/goals/{goal_id}', { body, params: { path: { goal_id: id } } })),
    onSuccess: refresh,
  });
}

export function useEndGoal() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE('/api/v1/profile/goals/{goal_id}', { params: { path: { goal_id: id } } })),
    onSuccess: refresh,
  });
}

export function useAddLab() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ body, key }: { body: LabIn; key: string }) =>
      unwrap(await api.POST('/api/v1/profile/labs', { body, params: { header: { 'Idempotency-Key': key } } })),
    onSuccess: refresh,
  });
}

export function useCorrectLab() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: LabIn }) =>
      unwrap(await api.PUT('/api/v1/profile/labs/{lab_result_id}', { body, params: { path: { lab_result_id: id } } })),
    onSuccess: refresh,
  });
}

export function useAddMedication() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ body, key }: { body: MedicationIn; key: string }) =>
      unwrap(await api.POST('/api/v1/medications', { body, params: { header: { 'Idempotency-Key': key } } })),
    onSuccess: refresh,
  });
}

export function useCorrectMedication() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: MedicationIn }) =>
      unwrap(await api.PUT('/api/v1/medications/{medication_id}', { body, params: { path: { medication_id: id } } })),
    onSuccess: refresh,
  });
}

// ---- Meals by photo (INC-03) ----

export function useAnalyzerInfo() {
  return useQuery({
    queryKey: keys.analyzer,
    staleTime: 60_000,
    queryFn: async () => unwrap(await api.GET('/api/v1/photo-meals/analyzer')),
  });
}

export async function createPhotoDraft(key: string) {
  return unwrap(await api.POST('/api/v1/photo-meals', { params: { header: { 'Idempotency-Key': key } } }));
}

export async function analyzePhoto(draftId: string, key: string) {
  return unwrap(
    await api.POST('/api/v1/photo-meals/{draft_id}/analyze', {
      params: { path: { draft_id: draftId }, header: { 'Idempotency-Key': key } },
    }),
  );
}

export async function abandonPhotoDraft(draftId: string) {
  return unwrap(await api.DELETE('/api/v1/photo-meals/{draft_id}', { params: { path: { draft_id: draftId } } }));
}

/** The draft; polls every 1.5 s while the model is working (the server ends it within its 30 s budget). */
export function usePhotoDraft(draftId: string | null) {
  return useQuery({
    queryKey: keys.photo(draftId ?? ''),
    enabled: !!draftId,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/photo-meals/{draft_id}', { params: { path: { draft_id: draftId! } } })),
    refetchInterval: (q) => (q.state.data?.status === 'analysing' ? 1500 : false),
  });
}

export function useConfirmPhotoMeal() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ id, body, key }: { id: string; body: PhotoConfirmIn; key: string }) =>
      unwrap(
        await api.POST('/api/v1/photo-meals/{draft_id}/confirm', {
          body,
          params: { path: { draft_id: id }, header: { 'Idempotency-Key': key } },
        }),
      ),
    onSuccess: refresh,
  });
}

// ---- Recommendations (INC-04) ----

const working = (status: string | undefined) => status === 'REQUESTED' || status === 'CANDIDATE';

/** The newest request, polled every second while the server is still checking (it ends within its 60 s budget). */
export function useLatestRecommendation() {
  return useQuery({
    queryKey: keys.recommendations,
    queryFn: async () => {
      const list = unwrap(await api.GET('/api/v1/recommendations', { params: { query: { limit: 1 } } }));
      return list[0] ?? null;
    },
    refetchInterval: (q) => (working(q.state.data?.status) ? 1000 : false),
  });
}

export function useAskRecommendation() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ body, key }: { body: RecommendationAsk; key: string }) =>
      unwrap(await api.POST('/api/v1/recommendations', { body, params: { header: { 'Idempotency-Key': key } } })),
    onSuccess: (rec) => client.setQueryData(keys.recommendations, rec),
  });
}

export function useAnotherOption() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, localTime, key }: { id: string; localTime: string; key: string }) =>
      unwrap(
        await api.POST('/api/v1/recommendations/{recommendation_id}/alternative', {
          body: { local_time: localTime },
          params: { path: { recommendation_id: id }, header: { 'Idempotency-Key': key } },
        }),
      ),
    onSuccess: (rec) => client.setQueryData(keys.recommendations, rec),
  });
}

// ---- Daily records, feedback and progress (INC-05) ----

export function useExercises() {
  return useQuery({
    queryKey: ['exercises'] as const,
    staleTime: Infinity, // reference data
    queryFn: async () => unwrap(await api.GET('/api/v1/daily-records/exercises')),
  });
}

export function useDailyRecords(start: string, end: string) {
  return useQuery({
    queryKey: [...keys.records, 'list', start, end] as const,
    queryFn: async () => unwrap(await api.GET('/api/v1/daily-records', { params: { query: { start, end } } })),
  });
}

export function useDailyRecord(id: string) {
  return useQuery({
    queryKey: [...keys.records, 'one', id] as const,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/daily-records/{record_id}', { params: { path: { record_id: id } } })),
  });
}

export function useAddRecords() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ records, key }: { records: DailyRecordIn[]; key: string }) =>
      unwrap(
        await api.POST('/api/v1/daily-records', { body: { records }, params: { header: { 'Idempotency-Key': key } } }),
      ),
    onSuccess: refresh,
  });
}

export function useCorrectRecord() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ id, body, key }: { id: string; body: DailyRecordIn; key: string }) =>
      unwrap(
        await api.PUT('/api/v1/daily-records/{record_id}', {
          body,
          params: { path: { record_id: id }, header: { 'Idempotency-Key': key } },
        }),
      ),
    onSuccess: refresh,
  });
}

export function useDeleteRecord() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async (id: string) =>
      unwrap(await api.DELETE('/api/v1/daily-records/{record_id}', { params: { path: { record_id: id } } })),
    onSuccess: refresh,
  });
}

/** Understands a sentence; saves nothing. */
export async function parseQuickAdd(text: string, localTime: string) {
  return unwrap(await api.POST('/api/v1/assistant/quick-add', { body: { text, local_time: localTime } }));
}

export function useProgress(start: string, end: string) {
  return useQuery({
    queryKey: [...keys.progress, start, end] as const,
    queryFn: async () => unwrap(await api.GET('/api/v1/progress', { params: { query: { start, end } } })),
  });
}

export function useSendFeedback() {
  const refresh = useRefreshAfterChange();
  return useMutation({
    mutationFn: async ({ id, body, key }: { id: string; body: FeedbackIn; key: string }) =>
      unwrap(
        await api.POST('/api/v1/recommendations/{recommendation_id}/feedback', {
          body,
          params: { path: { recommendation_id: id }, header: { 'Idempotency-Key': key } },
        }),
      ),
    onSuccess: refresh,
  });
}

// ---- Twin Lab (INC-06) ----

export function useCatalogue() {
  return useQuery({
    queryKey: ['catalogue'] as const,
    staleTime: Infinity, // reference data
    queryFn: async () => unwrap(await api.GET('/api/v1/catalogue')).filter((m) => !m.fixture),
  });
}

export function useSimulate() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ body, key }: { body: SimulateIn; key: string }) =>
      unwrap(await api.POST('/api/v1/simulations', { body, params: { header: { 'Idempotency-Key': key } } })),
    onSuccess: (s) => client.setQueryData([...keys.simulations, s.scenario_id], s),
  });
}

/** One simulation, polled while the server works on it (the server ends it within its time budget). */
export function useSimulation(id: string) {
  return useQuery({
    queryKey: [...keys.simulations, id] as const,
    queryFn: async () =>
      unwrap(await api.GET('/api/v1/simulations/{scenario_id}', { params: { path: { scenario_id: id } } })),
    refetchInterval: (q) => (q.state.data?.status === 'queued' ? 700 : false),
  });
}

export function useComparisons() {
  return useQuery({
    queryKey: [...keys.simulations, 'saved'] as const,
    queryFn: async () => unwrap(await api.GET('/api/v1/simulations/comparisons')),
  });
}

export function useSaveComparison() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({
      id,
      body,
      key,
    }: {
      id: string;
      body: { times_per_week: number; weeks: 4 | 8 | 12 };
      key: string;
    }) =>
      unwrap(
        await api.POST('/api/v1/simulations/{scenario_id}/save', {
          body,
          params: { path: { scenario_id: id }, header: { 'Idempotency-Key': key } },
        }),
      ),
    onSuccess: (s) => {
      client.setQueryData([...keys.simulations, s.scenario_id], s);
      return client.invalidateQueries({ queryKey: [...keys.simulations, 'saved'] });
    },
  });
}
