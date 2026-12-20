import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import type { Recommendation } from '@humantwin/api-client';
import { fireEvent, render, screen } from '@testing-library/react-native';

import SuggestScreen from '@/app/(tabs)/suggest';

const mockPush = jest.fn();
const mockAsk = jest.fn();
const mockOther = jest.fn();
const mockFeedback = jest.fn(async (_v: unknown) => ({ twin_version: 8 }));
let mockRec: Recommendation | null = null;
let mockAskError: (Error & { code?: string }) | null = null;

jest.mock('expo-router', () => ({
  useRouter: () => ({ push: mockPush }),
  useFocusEffect: () => undefined,
}));
jest.mock('@/lib/queries', () => ({
  useLatestRecommendation: () => ({ data: mockRec, isLoading: false, isError: false, refetch: jest.fn() }),
  useAskRecommendation: () => ({ mutate: mockAsk, isPending: false, error: mockAskError, reset: jest.fn() }),
  useAnotherOption: () => ({ mutate: mockOther, isPending: false, error: null, reset: jest.fn() }),
  useSendFeedback: () => ({ mutateAsync: mockFeedback, isPending: false, error: null }),
  useIdempotencyKey: () => ({ key: 'k', renew: jest.fn() }),
  useFoodSearch: () => ({ data: undefined }),
  useFood: () => ({ data: undefined }),
  usePreview: () => ({ data: undefined }),
}));

const src = { name: 'DRI for Sodium and Potassium (2019), CDRR', url: 'https://example.org/dri' };
const check = (check_type: string, result: string, text: string, rule: string | null = null) => ({
  check_type,
  result,
  text,
  rule,
  rule_text: rule ? `text of ${rule}` : null,
  sources: check_type === 'clinical_limits' ? [src] : [],
  queries_run: 3,
});
const released = {
  recommendation_id: 'r1',
  status: 'RELEASED',
  created_at: '2026-12-19T10:00:00Z',
  local_date: '2026-12-19',
  meal_type: 'lunch',
  twin_version: 7,
  message: null,
  fix: null,
  outdated_reason: null,
  alternative_to: null,
  checked_meal: 'Koshari',
  meal: {
    catalogue_meal_id: 'm1',
    name: 'Koshari',
    name_ar: 'كشري',
    cuisine: 'Egyptian',
    meal_types: ['lunch'],
    cost_level: 'low',
    reviewed: false,
    source: 'test',
    items: [{ food_id: 'f', name: 'Lentils, cooked', grams: 100, fdc_id: '1', food_name: 'Lentils' }],
    totals: {
      complete: true,
      nutrients: [{ key: 'energy_kcal', label: 'Energy', unit: 'kcal', value: 480, complete: true, missing_from: [] }],
    },
  },
  checks: [
    check('foods_known', 'PASSED', 'Every ingredient is known.'),
    check('allergies', 'PASSED', 'No ingredient is linked to milk.'),
    check('medicines', 'PASSED', 'Nothing found.', 'R5'),
    check('clinical_limits', 'PASSED', 'This makes 900 mg of sodium.'),
    check('twin_version', 'PASSED', 'Built on version 7.'),
  ],
  reasons: [{ text: 'It matches what you like: lentils.', basis: 'twin:preferences.like' }],
  limitations: [{ text: 'This recipe has not been reviewed.', basis: 'catalogue:reviewed' }],
  references: [],
  timing: [
    {
      medication: 'metformin',
      product: 'x',
      statements: [
        { summary: 's', limits: null, text: 'take with meals', source_url: 'https://dailymed.nlm.nih.gov/x' },
      ],
    },
  ],
  considered: [
    { meal: 'Peanut salad', outcome: 'BLOCKED', reason: 'Peanut dressing is linked to your peanut allergy.' },
  ],
  sources: [src],
  feedback: null,
  lifestyle: {
    used: [
      { kind: 'activity level', text: 'Active', date: '2026-12-19', use: 'It narrows your estimated energy need.' },
    ],
    recorded_not_used: [{ kind: 'sleep', text: '8 h', date: '2026-12-19', use: null }],
    unavailable: ['steps', 'stress'],
  },
} as unknown as Recommendation;
const ended = (over: object) => ({ ...released, meal: null, timing: [], ...over }) as unknown as Recommendation;

beforeEach(() => {
  jest.clearAllMocks();
  mockRec = null;
  mockAskError = null;
});

describe('Suggest screen', () => {
  it('asks for a meal of the chosen type', async () => {
    await render(<SuggestScreen />);
    await fireEvent.press(screen.getByText('Dinner'));
    await fireEvent.press(screen.getByTestId('ask'));
    expect(mockAsk.mock.calls[0][0]).toMatchObject({ key: 'k', body: { meal_type: 'dinner' } });
  });

  it('shows the meal, the five checks with rule and source, label timing and the meals left out', async () => {
    mockRec = released;
    await render(<SuggestScreen />);
    expect(screen.getByText('Koshari')).toBeTruthy();
    expect(screen.getByText(/version 7 of your twin/)).toBeTruthy();
    for (const label of ['Foods known', 'Allergies', 'Medicines', 'Nutrition limits', 'Twin version'])
      expect(screen.getByText(label)).toBeTruthy();
    await fireEvent.press(screen.getByTestId('check-medicines'));
    expect(screen.getByText('Rule R5: text of R5')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('check-clinical_limits'));
    expect(screen.getByText(/CDRR ↗/)).toBeTruthy();
    expect(screen.getByText('“take with meals”')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('considered'));
    expect(screen.getByText('Blocked')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('another'));
    expect(mockOther.mock.calls[0][0]).toMatchObject({ id: 'r1', key: 'k' });
    expect(JSON.stringify(screen.toJSON())).not.toMatch(/\b(un)?safe\b/i);
  });

  it('opens Twin Lab with the released recommendation identifier', async () => {
    mockRec = released;
    await render(<SuggestScreen />);
    await fireEvent.press(screen.getByTestId('simulate-recommendation'));
    expect(mockPush).toHaveBeenCalledWith(
      expect.objectContaining({
        pathname: '/lab',
        params: expect.objectContaining({ entryType: 'recommendation', entryId: 'r1' }),
      }),
    );
  });

  it('shows which records were used and which were not recorded', async () => {
    mockRec = released;
    await render(<SuggestScreen />);
    await fireEvent.press(screen.getByTestId('lifestyle'));
    expect(screen.getByText(/Activity level: Active .*Used\. It narrows/)).toBeTruthy();
    expect(screen.getByText(/Sleep: 8 h .*did not change the choice/)).toBeTruthy();
    expect(screen.getByText('Not recorded: steps, stress.')).toBeTruthy();
  });

  it('sends a decline with its reason and a new dislike', async () => {
    mockRec = released;
    await render(<SuggestScreen />);
    await fireEvent.press(screen.getByTestId('answer-declined'));
    await fireEvent.press(screen.getByText('I don’t like it'));
    await fireEvent.press(screen.getByRole('checkbox', { name: 'Lentils' }));
    await fireEvent.press(screen.getByTestId('send-feedback'));
    expect(mockFeedback.mock.calls[0][0]).toMatchObject({
      id: 'r1',
      key: 'k',
      body: { answer: 'declined', reasons: ['dont_like'], dislikes: ['Lentils'], rating: null, add_to_log: false },
    });
    expect(await screen.findByTestId('answer-declined')).toBeTruthy();
  });

  it('offers to log an eaten meal, and only once', async () => {
    mockRec = released;
    const view = await render(<SuggestScreen />);
    await fireEvent.press(screen.getByTestId('answer-followed'));
    await fireEvent.press(screen.getByTestId('send-feedback'));
    expect(mockFeedback.mock.calls[0][0]).toMatchObject({ body: { answer: 'followed', add_to_log: true } });
    await view.unmount();
    mockRec = {
      ...released,
      feedback: { feedback_id: 'f1', answer: 'followed', reasons: [], rating: 4, comment: null, meal_id: 'm9' },
    } as unknown as Recommendation;
    await render(<SuggestScreen />);
    expect(screen.getByText('Your answer: I ate this')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('answer-followed'));
    expect(screen.queryByText('Yes, add it')).toBeNull();
    await fireEvent.press(screen.getByTestId('send-feedback'));
    expect(mockFeedback.mock.calls[1][0]).toMatchObject({ body: { add_to_log: false, rating: 4 } });
  });

  it('offers the place to add what is missing', async () => {
    mockRec = ended({ status: 'NEEDS_INFORMATION', fix: 'medications', message: 'Choose the exact product.' });
    await render(<SuggestScreen />);
    expect(screen.getByText('Choose the exact product.')).toBeTruthy();
    await fireEvent.press(screen.getByTestId('fix'));
    expect(mockPush).toHaveBeenCalledWith('/medications');
  });

  it('offers a retry when the check did not finish, and only a reason when a meal is withheld', async () => {
    mockRec = ended({ status: 'INCOMPLETE', message: 'The graph did not answer.', checks: [] });
    const view = await render(<SuggestScreen />);
    await fireEvent.press(screen.getByTestId('retry'));
    expect(mockAsk).toHaveBeenCalledTimes(1);
    await view.unmount();
    mockRec = ended({ status: 'WITHHELD', message: 'No meal passed every check.' });
    await render(<SuggestScreen />);
    expect(screen.getByText('No meal passed every check.')).toBeTruthy();
    expect(screen.queryByTestId('retry')).toBeNull();
    expect(screen.queryByTestId('recommendation')).toBeNull();
  });

  it('keeps an outdated suggestion visible with its reason and no way to accept it', async () => {
    mockRec = { ...released, status: 'OUTDATED', outdated_reason: 'This changed: your allergies.' } as Recommendation;
    await render(<SuggestScreen />);
    expect(screen.getByText('This changed: your allergies.')).toBeTruthy();
    expect(screen.getByText('Koshari')).toBeTruthy();
    expect(screen.queryByTestId('another')).toBeNull();
    await fireEvent.press(screen.getByTestId('check-again'));
    expect(mockAsk).toHaveBeenCalled();
  });

  it('shows progress while the server is checking, and asks for a profile first', async () => {
    mockRec = ended({ status: 'REQUESTED' });
    const view = await render(<SuggestScreen />);
    expect(screen.getByTestId('working')).toBeTruthy();
    await view.unmount();
    mockRec = null;
    mockAskError = Object.assign(new Error('Fill in your profile first.'), { code: 'profile_needed' });
    await render(<SuggestScreen />);
    await fireEvent.press(screen.getByText('Complete “About you”'));
    expect(mockPush).toHaveBeenCalledWith('/profile/about');
  });
});
