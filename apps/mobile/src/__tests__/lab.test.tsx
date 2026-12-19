import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import type { Simulation } from '@humantwin/api-client';
import { fireEvent, render, screen } from '@testing-library/react-native';

import TwinLabScreen from '@/app/(tabs)/lab';
import SimulationScreen from '@/app/lab/[id]';
import { biggerText, differenceText, loadText, parseRef, referenceText, sideValue, weightSummary } from '@/lib/lab';

const mockPush = jest.fn();
const mockNavigate = jest.fn();
const mockRun = jest.fn();
const mockSave = jest.fn();
let mockParams: Record<string, string> = {};
let mockSim: Simulation;

jest.mock('react-native-reanimated', () => ({
  __esModule: true,
  default: { View: jest.requireActual<typeof import('react-native')>('react-native').View },
  useAnimatedStyle: (style: () => object) => style(),
  withTiming: (value: number) => value, // the native part is not there in tests
}));
jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush, navigate: mockNavigate, back: jest.fn() }),
  useLocalSearchParams: () => mockParams,
}));
const MEAL = '11111111-1111-4111-8111-111111111111';
const DISH = '22222222-2222-4222-8222-222222222222';
jest.mock('@/lib/queries', () => ({
  useMeals: () => ({
    data: [
      {
        meal_id: '11111111-1111-4111-8111-111111111111',
        meal_type: 'lunch',
        local_date: '2026-12-18',
        items: [{ name: 'Rice, white', grams: 200, unit: 'g' }],
      },
    ],
    isLoading: false,
  }),
  useCatalogue: () => ({
    data: [
      {
        catalogue_meal_id: '22222222-2222-4222-8222-222222222222',
        name: 'Lentil soup',
        name_ar: null,
        cuisine: 'Egyptian',
        items: [{ ingredient: 'lentils' }],
        totals: { complete: true, nutrients: [] },
      },
    ],
    isLoading: false,
  }),
  useComparisons: () => ({ data: [], isLoading: false, isError: false }),
  useSimulate: () => ({ mutate: mockRun, isPending: false, error: null, reset: jest.fn() }),
  useSimulation: () => ({ data: mockSim, isLoading: false, refetch: jest.fn() }),
  useSaveComparison: () => ({ mutate: mockSave, isPending: false, error: null, reset: jest.fn() }),
  useIdempotencyKey: () => ({ key: 'k', renew: jest.fn() }),
  useFoodSearch: () => ({ data: undefined }),
  useFood: () => ({ data: undefined }),
  usePreview: () => ({ data: undefined }),
}));

const model = (id: string) => ({
  model_id: id,
  model_version: '1.0.0',
  name: `Model ${id}`,
  what: 'what',
  population: 'Adults of 18 and over',
  references: [{ name: `Paper ${id}`, url: 'https://example.org' }],
  uncertainty: 'The band is not a confidence interval.',
  assumptions: ['Activity level 1.6 is assumed.'],
});
const energy = (v: number) => ({
  key: 'energy_kcal',
  label: 'Energy',
  unit: 'kcal',
  value: v,
  complete: true,
  missing_from: [],
});
const meal = (kind: string, id: string, name: string, over = {}) => ({
  kind,
  id,
  name,
  name_ar: null,
  reviewed: true,
  items: [],
  energy: energy(500),
  outcome: 'checks_passed',
  rule_broken: null,
  checks: [
    { check_type: 'allergies', result: 'PASSED', text: 'ok', rule: null, rule_text: null, sources: [], queries_run: 1 },
  ],
  ...over,
});
const flat = (kg: number) => Array.from({ length: 85 }, () => kg);
const line = (kg: number) => ({ mid: flat(kg), low: flat(kg - 2), high: flat(kg + 2) });
const load = (over = {}) => ({
  foods: [],
  load: 34,
  low: 28,
  high: 39,
  complete: true,
  band: 'high',
  unknown_foods: [],
  unknown_carbs_g: 0,
  ...over,
});
const done = {
  scenario_id: 's1',
  status: 'done',
  message: null,
  created_at: '2026-12-19T10:00:00Z',
  times_per_week: 5,
  weeks: 12,
  twin_version: 4,
  current_twin_version: 4,
  a: meal('logged', MEAL, 'Your lunch'),
  b: meal('catalogue', DISH, 'Lentil soup'),
  day: {
    model: model('day-totals'),
    date: '2026-12-19',
    other_meals: 1,
    compared: [
      {
        nutrient: 'sodium',
        label: 'Sodium',
        kind: 'CDRR',
        unit: 'mg',
        lower: null,
        upper: 2300,
        a: { value: 2600, complete: false, status: 'above' },
        b: { value: null, complete: false, status: 'unknown' },
        source: { name: 'DRI', url: 'https://example.org' },
      },
    ],
    totals: [],
    references_note: null,
  },
  weight: {
    model: model('hall-adult'),
    status: 'done',
    reasons: [],
    cautions: [{ code: 'bmi', text: 'Your body mass index is below 18.5.', fix: null }],
    start_date: '2026-12-19',
    start_kg: 70,
    current: line(70),
    current_measured: null,
    options: [1, 2, 3, 4, 5, 6, 7].map((n) => ({
      times_per_week: n,
      daily_change_kcal: -10 * n,
      line: line(70 - n / 2),
      difference: [4, 8, 12].map((w) => ({ weeks: w, kg: -n / 2, low: -n / 2 - 0.3, high: -n / 2 + 0.3 })),
      measured: null,
    })),
    measurements: [],
  },
  glycemic: {
    model: model('glycemic-load'),
    a: load(),
    b: load({
      load: 12,
      low: 12,
      high: 12,
      complete: false,
      band: null,
      unknown_foods: ['Falafel'],
      unknown_carbs_g: 27,
    }),
    bigger: 'unclear',
    cut_offs: { low: 10, high: 20 },
  },
  saved: null,
} as unknown as Simulation;

beforeEach(() => {
  jest.clearAllMocks();
  mockParams = {};
  mockSim = done;
});

describe('wording', () => {
  it('reads links from other screens', () => {
    expect(parseRef(`logged:${MEAL}`)).toEqual({ kind: 'logged', id: MEAL });
    expect(parseRef('')).toBeNull();
    expect(parseRef('other:1')).toBeNull();
  });

  it('names the direction and the range of a difference', () => {
    expect(differenceText({ kg: -2.15, low: -2.53, high: -1.83 })).toMatch(
      /^about 2\.[12] kg lower \(range 1\.8 to 2\.5 kg lower\)$/,
    );
    expect(differenceText({ kg: 1, low: 0.8, high: 1.2 })).toBe('about 1.0 kg higher (range 0.8 to 1.2 kg higher)');
    expect(differenceText({ kg: 0, low: 0, high: 0 })).toBe('about the same');
  });

  it('never shows an unknown as zero', () => {
    const c = { unit: 'mg' };
    expect(sideValue(c, { value: null, complete: false, status: 'unknown' })).toBe('unknown');
    expect(sideValue(c, { value: 2600, complete: false, status: 'above' })).toBe('at least 2,600 mg');
    expect(loadText({ load: null, low: null, high: null, complete: false })).toBe('unknown');
    expect(loadText({ load: 12, low: 12, high: 12, complete: false })).toBe('at least 12');
    expect(loadText({ load: 34, low: 28, high: 39, complete: true })).toBe('34 (range 28–39)');
  });

  it('describes references and estimates without a promise', () => {
    expect(referenceText({ lower: null, upper: 2300, unit: 'mg' })).toBe('Up to 2,300 mg');
    expect(referenceText({ lower: 45, upper: 65, unit: '% of energy' })).toBe('45–65% of the day’s energy');
    const text = weightSummary(done.weight!, 5, 12);
    expect(text).toContain('5 times a week');
    expect(text).toContain('2.5 kg lower');
    expect(text.toLowerCase()).not.toContain('you will');
    expect(biggerText('unclear')).toContain('neither');
  });
});

describe('Twin Lab', () => {
  it('compares a linked meal with one from the list', async () => {
    mockParams = { a: `logged:${MEAL}`, b: '' };
    await render(<TwinLabScreen />);
    expect(screen.getByText('Lunch, 2026-12-18')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('slot-b'));
    await fireEvent.press(screen.getByTestId(`pick-${DISH}`));
    await fireEvent.press(screen.getByTestId('run'));
    const { body } = mockRun.mock.calls[0][0] as { body: unknown };
    expect(body).toMatchObject({ a: { kind: 'logged', id: MEAL }, b: { kind: 'catalogue', id: DISH } });
  });

  it('cannot compare a meal with itself', async () => {
    mockParams = { a: `logged:${MEAL}`, b: `logged:${MEAL}` };
    await render(<TwinLabScreen />);
    expect(screen.getByText('Choose two different meals.')).toBeTruthy();
    expect(screen.getByTestId('run')).toBeDisabled();
  });
});

describe('Simulation result', () => {
  it('shows model, people it was made for, and both values as text on every tab', async () => {
    await render(<SimulationScreen />);
    expect(screen.getByText('As it is: at least 2,600 mg, above the reference')).toBeTruthy();
    expect(screen.getByText('With the swap: unknown, not fully known')).toBeTruthy();
    expect(screen.getByTestId('checks-line-a')).toHaveTextContent('Passed: allergies.');
    for (const [tab, id] of [
      ['Today', 'day-totals'],
      ['Weeks', 'hall-adult'],
      ['Blood sugar', 'glycemic-load'],
    ]) {
      await fireEvent.press(screen.getByText(tab));
      expect(screen.getByText(`Model ${id}`)).toBeTruthy();
      expect(screen.getByText('Made for: Adults of 18 and over')).toBeTruthy();
      await fireEvent.press(screen.getByTestId(`drawer-${id}`));
      expect(screen.getByText('• Activity level 1.6 is assumed.')).toBeTruthy();
      expect(screen.getByText(`Paper ${id} ↗`)).toBeTruthy();
      expect(screen.getByText('The band is not a confidence interval.')).toBeTruthy();
      expect(JSON.stringify(screen.toJSON()).toLowerCase()).not.toMatch(/you will|\bsafe\b/);
    }
    expect(screen.getByText(/could be up to 39/)).toBeTruthy();
  });

  it('changes the estimate with the swaps per week and saves that choice', async () => {
    await render(<SimulationScreen />);
    await fireEvent.press(screen.getByText('Weeks'));
    expect(screen.getByTestId('cautions')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('times-2'));
    await fireEvent.press(screen.getByText('4 weeks'));
    expect(screen.getByTestId('weight-summary')).toHaveTextContent(/2 times a week.*4 weeks at about 1\.0 kg lower/);
    await fireEvent.press(screen.getByTestId('save'));
    expect(mockSave.mock.calls[0][0]).toMatchObject({ id: 's1', body: { times_per_week: 2, weeks: 4 } });
  });

  it('explains a refusal and links to the missing answer', async () => {
    mockSim = {
      ...done,
      weight: {
        ...done.weight!,
        status: 'not_run',
        current: null,
        options: [],
        reasons: [{ code: 'height_missing', text: 'Your height is missing, and the model needs it.', fix: 'about' }],
      },
    } as Simulation;
    await render(<SimulationScreen />);
    await fireEvent.press(screen.getByText('Weeks'));
    expect(screen.getByText('Your height is missing, and the model needs it.')).toBeTruthy();
    expect(screen.queryByTestId('weight-band')).toBeNull();
    await fireEvent.press(screen.getByTestId('gate-fix'));
    expect(mockPush).toHaveBeenCalledWith('/profile/about');
  });

  it('shows a blocked meal without any numbers', async () => {
    mockSim = {
      ...done,
      status: 'blocked',
      message: 'Peanut salad is not simulated. Peanuts are linked to your allergy.',
      day: null,
      weight: null,
      glycemic: null,
      b: meal('catalogue', DISH, 'Peanut salad', { outcome: 'blocked' }),
    } as unknown as Simulation;
    await render(<SimulationScreen />);
    expect(screen.getByTestId('state-blocked')).toBeTruthy();
    expect(screen.queryByTestId('panel-day')).toBeNull();
    expect(screen.queryByTestId('save')).toBeNull();
  });
});
