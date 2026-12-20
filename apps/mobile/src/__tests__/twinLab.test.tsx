import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { fireEvent, render, screen } from '@testing-library/react-native';

import TwinLabScreen from '@/app/(tabs)/lab';
import type { EligibilityOut, Run } from '@/lib/simulation';

const mockPush = jest.fn();
const mockRunCreate = jest.fn(async (_payload: unknown) => ({ run_id: 'run-1', job_id: 'job-1' }));
const mockSave = jest.fn(async (_payload: unknown) => ({ comparison_id: 'comparison-1' }));
const mockRefetch = jest.fn();
let mockLoading = false;
let mockEligibility: EligibilityOut;
let mockRun: Run | undefined;
let mockUnavailable = false;

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush }),
  useLocalSearchParams: () => ({}),
  useFocusEffect: () => undefined,
}));
jest.mock('@tanstack/react-query', () => ({ useQuery: () => ({ data: undefined, isFetching: false }) }));
jest.mock('@/lib/api', () => ({ apiBaseUrl: 'http://localhost:8000', session: { get: () => null } }));
jest.mock('@/lib/queries', () => ({ useMeals: () => ({ data: [], refetch: mockRefetch }) }));
jest.mock('@/components/meal', () => ({ FoodSearch: () => null, ItemRow: () => null, SourceLink: () => null }));
jest.mock('@/components/simulation/Results', () => {
  const { Text } = jest.requireActual<typeof import('react-native')>('react-native');
  return { RunResults: () => <Text>Run result</Text> };
});
jest.mock('@/lib/simulation', () => ({
  ...jest.requireActual<typeof import('@/lib/simulation')>('@/lib/simulation'),
  useSimulationEligibility: () => ({
    data: mockUnavailable ? undefined : mockEligibility,
    isLoading: mockLoading,
    isError: mockUnavailable,
    error: mockUnavailable ? new Error('Twin Lab API is not available on this server yet.') : null,
    refetch: mockRefetch,
  }),
  useCatalogue: () => ({
    data: [
      { catalogue_meal_id: 'a', name: 'First meal', reviewed: false },
      { catalogue_meal_id: 'b', name: 'Second meal', reviewed: false },
    ],
    refetch: mockRefetch,
  }),
  useCreateSimulation: () => ({ mutateAsync: mockRunCreate, reset: jest.fn(), isPending: false }),
  useSimulationRun: (id: string | null) => ({
    data: id ? mockRun : undefined,
    isLoading: !!id && !mockRun,
    refetch: mockRefetch,
  }),
  useSavedComparisons: () => ({ data: [], refetch: mockRefetch }),
  useSaveComparison: () => ({ mutateAsync: mockSave, reset: jest.fn(), isPending: false }),
}));

const chip = { status: 'INCOMPLETE' as const, checks: [] };
beforeEach(() => {
  jest.clearAllMocks();
  mockLoading = false;
  mockUnavailable = false;
  mockRun = undefined;
  mockEligibility = {
    level1: { ok: true, reasons: [] },
    level2: { ok: false, reasons: ['not_assessed'] },
    level3: { ok: true, reasons: [] },
    twin_version: 12,
    mock: true,
  };
});
async function chooseMeals() {
  await fireEvent.press(screen.getByLabelText('A · Base: Choose meal'));
  await fireEvent.press(screen.getByText('First meal'));
  await fireEvent.press(screen.getByLabelText('B · Alternative: Choose meal'));
  await fireEvent.press(screen.getByText('Second meal'));
}

describe('Twin Lab workflow', () => {
  it('keeps the simulator disabled until two meals are selected, then posts the C1 request and polls', async () => {
    await render(<TwinLabScreen />);
    expect(screen.getByTestId('simulate').props.accessibilityState.disabled).toBe(true);
    await chooseMeals();
    await fireEvent.press(screen.getByText('Swap A and B'));
    await fireEvent.press(screen.getByTestId('simulate'));
    expect(mockRunCreate.mock.calls[0][0]).toMatchObject({
      body: {
        kind: 'day_effect',
        base: { type: 'catalogue_meal', id: 'b' },
        alternative: { type: 'catalogue_meal', id: 'a' },
      },
    });
    expect(screen.getByTestId('run-loading')).toBeTruthy();
  });
  it('blocks real-model ineligibility and links to the profile', async () => {
    mockEligibility = {
      ...mockEligibility,
      mock: false,
      level2: { ok: false, reasons: ['age_under_18', 'pregnancy', 'missing_height'] },
    };
    await render(<TwinLabScreen />);
    await chooseMeals();
    await fireEvent.press(screen.getByText('Weeks'));
    expect(screen.getByText(/not applicable under age 18/)).toBeTruthy();
    expect(screen.getByText(/not applicable during pregnancy/)).toBeTruthy();
    expect(screen.getByText(/Height is missing/)).toBeTruthy();
    expect(screen.getByTestId('simulate').props.accessibilityState.disabled).toBe(true);
    await fireEvent.press(screen.getByText('Complete your profile'));
    expect(mockPush).toHaveBeenCalledWith('/profile/about');
  });
  it('saves a completed development comparison by run ID only', async () => {
    mockRun = {
      run_id: 'run-1',
      kind: 'day_effect',
      status: 'done',
      status_reason: 'Synthetic fixture',
      mock: true,
      twin_version: 12,
      model: {
        id: 'simulation-contract-stub',
        version: '0.1',
        name: 'Synthetic API fixture',
        population: 'Development only',
        references: [],
      },
      inputs: {},
      assumptions: [],
      unknowns: [],
      safety: { base: chip, alternative: chip },
      outputs: { nutrients: [] },
    };
    await render(<TwinLabScreen />);
    await chooseMeals();
    await fireEvent.press(screen.getByTestId('simulate'));
    await fireEvent.press(screen.getByTestId('save-comparison'));
    expect(mockSave.mock.calls[0][0]).toMatchObject({ id: 'run-1' });
    expect(screen.getByText('Saved separately from the twin. No meal records were changed.')).toBeTruthy();
  });
  it('handles an unavailable backend without silently falling back to fabricated data', async () => {
    mockUnavailable = true;
    await render(<TwinLabScreen />);
    expect(screen.getByText(/Twin Lab API is not available/)).toBeTruthy();
    expect(screen.getByTestId('simulate').props.accessibilityState.disabled).toBe(true);
    await fireEvent.press(screen.getByText('Retry model availability'));
    expect(mockRefetch).toHaveBeenCalled();
  });
  it('has a loading state before eligibility returns', async () => {
    mockLoading = true;
    await render(<TwinLabScreen />);
    expect(screen.getByTestId('eligibility-loading')).toBeTruthy();
  });
});
