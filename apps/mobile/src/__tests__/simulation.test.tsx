import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import { fireEvent, render, screen } from '@testing-library/react-native';

import { RunResults, validTrajectory } from '@/components/simulation/Results';
import {
  canShowOutputs,
  eligibilityFor,
  type Check,
  type Run,
  type RunStatus,
  type WeightEffect,
} from '@/lib/simulation';

jest.mock('@/lib/api', () => ({ apiBaseUrl: 'http://localhost:8000', session: { get: () => null } }));
jest.mock('react-native-reanimated', () => {
  const { View } = jest.requireActual<typeof import('react-native')>('react-native');
  return {
    __esModule: true,
    default: { View },
    useReducedMotion: () => true,
    useSharedValue: (value: number) => ({ value }),
    useAnimatedStyle: () => ({}),
    withTiming: (value: number) => value,
  };
});

const checks: Check[] = ['foods_known', 'allergies', 'medicines', 'clinical_limits', 'twin_version'].map((check) => ({
  check,
  result: 'PASSED',
  detail: 'Fixture check',
  rule_id: null,
}));
const valid: Run = {
  run_id: 'fixture',
  kind: 'day_effect',
  status: 'done',
  status_reason: null,
  twin_version: 12,
  mock: false,
  model: {
    id: 'test-model',
    version: '1',
    name: 'Test fixture model',
    population: 'Fixture population',
    references: [{ label: 'Example source', url: 'https://example.org' }],
  },
  inputs: { date: '2026-12-19' },
  assumptions: ['Fixture uncertainty'],
  unknowns: ['Fibre unknown'],
  safety: { base: { status: 'RELEASED', checks }, alternative: { status: 'RELEASED', checks } },
  outputs: {
    nutrients: [
      {
        key: 'sodium',
        unit: 'mg',
        today_without: 500,
        with_base: 700,
        with_alternative: 650,
        reference: { low: null, high: 1000, kind: 'fixture', source: 'Fixture reference' },
        status_base: 'within',
        status_alternative: 'within',
      },
      {
        key: 'fibre',
        unit: 'g',
        today_without: null,
        with_base: null,
        with_alternative: null,
        reference: { low: null, high: null, kind: 'fixture', source: 'Unknown' },
        status_base: 'unknown',
        status_alternative: 'unknown',
      },
    ],
  },
};
const fixtureWeight: WeightEffect = {
  days: [0, 28],
  current: { mean: [70, 70], low: [69.5, 69.5], high: [70.5, 70.5] },
  change: { mean: [70, 70], low: [69.5, 69.5], high: [70.5, 70.5] },
  at_weeks: { '4': { current: 70, change: 70 } },
  observations: [{ date: '2026-12-20', kg: 70 }],
  mae_kg: null,
};

beforeEach(() => {
  jest.clearAllMocks();
});

describe('C1 eligibility and results', () => {
  it('preserves missing height, under-age and pregnancy refusal reasons', () => {
    const level2 = { ok: false, reasons: ['age_under_18', 'pregnancy', 'missing_height'] };
    expect(
      eligibilityFor(
        { level1: { ok: true, reasons: [] }, level2, level3: { ok: true, reasons: [] }, twin_version: 12, mock: false },
        'weight_trajectory',
      ),
    ).toEqual(level2);
  });
  it('shows both scenarios, reference and unknown, with model evidence', async () => {
    await render(<RunResults run={valid} />);
    expect(screen.getByTestId('day-results')).toBeTruthy();
    expect(screen.getByText(/700 mg · within/)).toBeTruthy();
    expect(screen.getByText(/650 mg · within/)).toBeTruthy();
    expect(screen.getAllByText(/Unknown · unknown/)).toHaveLength(2);
    await fireEvent.press(screen.getByTestId('assumptions'));
    expect(screen.getByText(/Fixture uncertainty/)).toBeTruthy();
    expect(screen.getByText(/Example source/)).toBeTruthy();
  });
  it('labels a stub response, never treats absent check details as passed', async () => {
    const mock: Run = {
      ...valid,
      mock: true,
      model: { ...valid.model, id: 'simulation-contract-stub' },
      safety: { base: { status: 'INCOMPLETE', checks: [] }, alternative: { status: 'INCOMPLETE', checks: [] } },
    };
    await render(<RunResults run={mock} />);
    expect(screen.getByText(/Development fixture only/)).toBeTruthy();
    expect(screen.getAllByText('Allergies: Not assessed')).toHaveLength(2);
  });
  it('does not show outputs for a failed alternative even if server sends outputs', async () => {
    const blocked: Run = {
      ...valid,
      status: 'blocked',
      safety: {
        ...valid.safety,
        alternative: {
          status: 'WITHHELD',
          checks: [{ check: 'allergies', result: 'FAILED', detail: 'Allergen conflict', rule_id: 'R1' }],
        },
      },
    };
    expect(canShowOutputs(blocked)).toBe(false);
    expect(canShowOutputs({ ...blocked, status: 'done' })).toBe(false);
    await render(<RunResults run={blocked} />);
    expect(screen.getByText('Allergies: Failed')).toBeTruthy();
    expect(screen.queryByTestId('day-results')).toBeNull();
  });
  it('withholds unassessed real-model outputs', () => {
    expect(canShowOutputs({ ...valid, safety: { ...valid.safety, base: { status: 'RELEASED', checks: [] } } })).toBe(
      false,
    );
  });
  for (const state of ['queued', 'running', 'not_applicable', 'error'] as RunStatus[]) {
    it(`renders the ${state} state without a scientific output`, async () => {
      await render(<RunResults run={{ ...valid, status: state }} />);
      expect(screen.getByTestId(`run-${state}`)).toBeTruthy();
      expect(screen.queryByTestId('day-results')).toBeNull();
    });
  }
  it('renders both trajectory ranges, units and observation error without inventing values', async () => {
    expect(validTrajectory(fixtureWeight)).toBe(true);
    expect(validTrajectory({ ...fixtureWeight, change: { ...fixtureWeight.change, mean: [] } })).toBe(false);
    await render(<RunResults run={{ ...valid, kind: 'weight_trajectory', outputs: fixtureWeight }} />);
    expect(screen.getByTestId('weight-results')).toBeTruthy();
    expect(screen.getByTestId('trajectory-summary').props.children).toContain('69.5–70.5 kg');
    expect(screen.getByText('Mean absolute error: Unknown')).toBeTruthy();
  });
  it('identifies unknown glycemic load instead of assigning a category', async () => {
    await render(
      <RunResults
        run={{
          ...valid,
          kind: 'glycemic_load',
          outputs: {
            base: {
              gl: null,
              category: 'unknown',
              foods: [{ name: 'Test food', gi: null, available_carb_g: null, gl: null, source_row: null }],
            },
            alternative: { gl: 13, category: 'medium', foods: [] },
          },
        }}
      />,
    );
    expect(screen.getByTestId('glycemic-results')).toBeTruthy();
    expect(screen.getByText(/not a personal blood-glucose prediction/)).toBeTruthy();
    expect(screen.getByText('Category: medium')).toBeTruthy();
    expect(screen.getByText('GI: Unknown · Available carbohydrate: Unknown · GL: Unknown')).toBeTruthy();
  });
  it('marks historical twin versions', async () => {
    await render(<RunResults run={valid} stale />);
    expect(screen.getByText(/earlier twin version/)).toBeTruthy();
  });
});
