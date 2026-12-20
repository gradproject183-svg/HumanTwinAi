/** C1 contract adapter for the parallel INC-06B branch.
 * Shapes mirror INC-06A schemas.py (d693b8e). The shared generated client does not
 * have these paths on main yet; replace this adapter with generated types after integration.
 */
import { newIdempotencyKey } from '@humantwin/api-client';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import { api, apiBaseUrl, errorMessage, session, unwrap, type ApiFailure } from './api';
import { createAuthFetch } from './authFetch';

export type Kind = 'day_effect' | 'weight_trajectory' | 'glycemic_load';
export type MealRef =
  | { type: 'logged_meal' | 'catalogue_meal' | 'recommendation'; id: string }
  | { type: 'custom'; items: { food_id: string; grams: number }[] };
export type MealChoice = { ref: MealRef; label: string; detail?: string; date?: string };
export type Weeks = 4 | 8 | 12;
export type RunIn = {
  kind: Kind;
  base: MealRef;
  alternative: MealRef;
  date: string;
  weeks?: Weeks;
  times_per_week?: number;
};
export type Eligibility = { ok: boolean; reasons: string[] };
export type EligibilityOut = {
  level1: Eligibility;
  level2: Eligibility;
  level3: Eligibility;
  twin_version: number;
  mock: boolean;
};
export type RunStatus = 'queued' | 'running' | 'done' | 'blocked' | 'not_applicable' | 'error';
export type Check = {
  check: string;
  result: 'PASSED' | 'FAILED' | 'UNRESOLVED' | 'NOT_APPLICABLE' | 'ERROR';
  rule_id: string | null;
  detail: string;
};
export type MealChecks = {
  status: 'RELEASED' | 'WITHHELD' | 'NEEDS_INFORMATION' | 'INCOMPLETE';
  checks: Check[];
};
export type Nutrient = {
  key: string;
  unit: string;
  today_without: number | null;
  with_base: number | null;
  with_alternative: number | null;
  reference: { low: number | null; high: number | null; kind: string; source: string };
  status_base: 'below' | 'within' | 'above' | 'unknown';
  status_alternative: 'below' | 'within' | 'above' | 'unknown';
};
export type DayEffect = { nutrients: Nutrient[] };
export type Trajectory = { mean: number[]; low: number[]; high: number[] };
export type WeightEffect = {
  days: number[];
  current: Trajectory;
  change: Trajectory;
  at_weeks: Record<string, { current: number; change: number }>;
  observations: { date: string; kg: number }[];
  mae_kg: number | null;
};
export type GlycemicMeal = {
  gl: number | null;
  category: 'low' | 'medium' | 'high' | 'unknown';
  foods: {
    name: string;
    gi: number | null;
    available_carb_g: number | null;
    gl: number | null;
    source_row: string | null;
  }[];
};
export type GlycemicEffect = { base: GlycemicMeal; alternative: GlycemicMeal };
export type Run = {
  run_id: string;
  kind: Kind;
  status: RunStatus;
  status_reason: string | null;
  twin_version: number;
  mock: boolean;
  model: {
    id: string;
    version: string;
    name: string;
    population: string;
    references: { label: string; url: string }[];
  };
  inputs: Record<string, unknown>;
  assumptions: string[];
  unknowns: string[];
  safety: { base: MealChecks; alternative: MealChecks };
  outputs: DayEffect | WeightEffect | GlycemicEffect | null;
};
export type Comparison = {
  comparison_id: string;
  run_id: string;
  note: string | null;
  created_at: string;
  mock: boolean;
};

export const KIND_OPTIONS: { value: Kind; label: string }[] = [
  { value: 'day_effect', label: 'Today' },
  { value: 'weight_trajectory', label: 'Weeks' },
  { value: 'glycemic_load', label: 'Blood sugar load' },
];
const LEVEL: Record<Kind, 'level1' | 'level2' | 'level3'> = {
  day_effect: 'level1',
  weight_trajectory: 'level2',
  glycemic_load: 'level3',
};
export const eligibilityFor = (e: EligibilityOut, kind: Kind) => e[LEVEL[kind]];
export const isWorking = (run: Run | undefined) => run?.status === 'queued' || run?.status === 'running';
export const isMock = (run: Run) => run.mock === true || run.model.id === 'simulation-contract-stub';

/** Only display outputs after the independent gate; fixtures are explicitly development-only. */
export function canShowOutputs(run: Run): boolean {
  if (run.status !== 'done' || !run.outputs) return false;
  const shapeMatches =
    run.kind === 'day_effect'
      ? 'nutrients' in run.outputs
      : run.kind === 'weight_trajectory'
        ? 'days' in run.outputs
        : 'base' in run.outputs && 'alternative' in run.outputs;
  if (!shapeMatches) return false;
  const sides = [run.safety.base, run.safety.alternative];
  if (sides.some((side) => side.checks.some((c) => c.result === 'FAILED'))) return false;
  if (isMock(run)) return __DEV__;
  const required = ['foods_known', 'allergies', 'medicines', 'clinical_limits', 'twin_version'];
  return sides.every(
    (side) =>
      side.status === 'RELEASED' &&
      required.every((name) =>
        side.checks.some((c) => c.check === name && ['PASSED', 'NOT_APPLICABLE'].includes(c.result)),
      ) &&
      side.checks.every((c) => ['PASSED', 'NOT_APPLICABLE'].includes(c.result)),
  );
}

export const ELIGIBILITY_TEXT: Record<string, string> = {
  age_under_18: 'This model is not applicable under age 18.',
  pregnancy: 'This model is not applicable during pregnancy.',
  breastfeeding: 'This model is not applicable during breastfeeding.',
  missing_height: 'Height is missing from your profile.',
  missing_weight: 'Weight is missing from your profile.',
  missing_birth_date: 'Birth date is missing from your profile.',
  missing_sex: 'Sex is missing from your profile.',
  not_assessed: 'The development server has not assessed eligibility.',
};

const authFetch = createAuthFetch(apiBaseUrl, session);
async function request<T>(path: string, body?: unknown, key?: string): Promise<T> {
  // POST idempotency keys are supplied by the caller and retained across retry.
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 15_000);
  try {
    const response = await authFetch(`${apiBaseUrl}/api/v1/simulation${path}`, {
      signal: controller.signal,
      method: body === undefined ? 'GET' : 'POST',
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
      headers: {
        Accept: 'application/json',
        ...(body === undefined
          ? {}
          : { 'Content-Type': 'application/json', 'Idempotency-Key': key ?? newIdempotencyKey() }),
      },
    });
    const data: unknown = await response.json().catch(() => undefined);
    if (!response.ok) {
      const err: ApiFailure = new Error(
        response.status === 404 || response.status === 503
          ? 'Twin Lab API is not available on this server yet.'
          : errorMessage(data, 'Simulation request failed. Try again.'),
      );
      err.status = response.status;
      throw err;
    }
    if (data === undefined) throw new Error('The simulation server returned no data.');
    return data as T;
  } finally {
    clearTimeout(timer);
  }
}

export const simulationApi = {
  eligibility: () => request<EligibilityOut>('/eligibility'),
  create: (body: RunIn, key: string) => request<{ run_id: string; job_id: string }>('/runs', body, key),
  run: (id: string) => request<Run>(`/runs/${encodeURIComponent(id)}`),
  comparisons: () => request<Comparison[]>('/comparisons'),
  save: (id: string, key: string) => request<Comparison>('/comparisons', { run_id: id }, key),
};

export function useSimulationEligibility() {
  return useQuery({ queryKey: ['simulation', 'eligibility'], queryFn: simulationApi.eligibility, retry: false });
}
export function useSimulationRun(id: string | null) {
  return useQuery({
    queryKey: ['simulation', 'run', id],
    enabled: Boolean(id),
    queryFn: () => simulationApi.run(id!),
    retry: false,
    refetchInterval: (q) => (isWorking(q.state.data) && !q.state.error && q.state.dataUpdateCount < 30 ? 1500 : false),
  });
}
export function useCreateSimulation() {
  return useMutation({ mutationFn: ({ body, key }: { body: RunIn; key: string }) => simulationApi.create(body, key) });
}
export function useSavedComparisons() {
  return useQuery({ queryKey: ['simulation', 'comparisons'], queryFn: simulationApi.comparisons, retry: false });
}
export function useSaveComparison() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, key }: { id: string; key: string }) => simulationApi.save(id, key),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['simulation', 'comparisons'] }),
  });
}
export function useCatalogue() {
  return useQuery({
    queryKey: ['simulation', 'catalogue'],
    queryFn: async () => unwrap(await api.GET('/api/v1/catalogue')),
  });
}
