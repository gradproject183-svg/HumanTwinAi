import { beforeEach, describe, expect, it, jest } from '@jest/globals';
import type { AssistantReply } from '@humantwin/api-client';
import { act, fireEvent, render, screen } from '@testing-library/react-native';

import AssistantScreen from '@/app/assistant';
import { chosenItems, screenOf, startChoices } from '@/lib/assistant';

const mockPush = jest.fn();
const mockDismissTo = jest.fn();
const mockPost = jest.fn<(path: string, options: { body: { text: string } }) => Promise<unknown>>();
const mockRecords = jest.fn(async (_v: unknown) => ({ twin_version: 9, records: [] }));
const mockMeal = jest.fn(async (_v: unknown) => ({ twin_version: 10, meal: { meal_id: 'm' } }));
const mockAsk = jest.fn(async (_v: unknown) => ({ recommendation_id: 'r' }));

jest.mock('expo-router', () => ({ useRouter: () => ({ push: mockPush, dismissTo: mockDismissTo }) }));
jest.mock('@/lib/api', () => ({
  api: { POST: (path: string, options: { body: { text: string } }) => mockPost(path, options) },
  unwrap: (r: { data?: unknown; error?: string }) => {
    if (r.error) throw new Error(r.error);
    return r.data;
  },
}));
jest.mock('@/lib/queries', () => ({
  useAddRecords: () => ({ mutateAsync: mockRecords, isPending: false, error: null }),
  useAddMeal: () => ({ mutateAsync: mockMeal, isPending: false, error: null }),
  useAskRecommendation: () => ({ mutateAsync: mockAsk, isPending: false, error: null }),
  useIdempotencyKey: () => ({ key: 'k', renew: jest.fn() }),
  useExercises: () => ({ data: [{ key: 'walking', label: 'Walking' }] }),
  useFood: () => ({ data: undefined }),
  useFoodSearch: () => ({ data: undefined, isFetching: false, error: null }),
  usePreview: () => ({ data: undefined, isFetching: false, error: null }),
}));

const reply = (over: Partial<AssistantReply>): AssistantReply => ({
  reply: 'ok',
  language: 'en',
  intent: 'help',
  proposals: [],
  meal: null,
  actions: [],
  checks: [],
  sources: [],
  suggestions: [],
  used_llm: false,
  twin_version: null,
  ...over,
});
const food = (id: string, name: string) => ({ food_id: id, fdc_id: id, name, source_url: `https://fdc/${id}` });

async function say(text: string, answer: AssistantReply) {
  mockPost.mockResolvedValueOnce({ data: answer });
  await render(<AssistantScreen />);
  await fireEvent.changeText(screen.getByTestId('message'), text);
  await act(async () => {
    await fireEvent.press(screen.getByTestId('send'));
  });
}

beforeEach(() => {
  jest.clearAllMocks();
});

describe('assistant screen', () => {
  it('shows a refusal with its check, rule and source, and sends only the text and the clock', async () => {
    await say(
      'Can I eat tahini?',
      reply({
        reply: 'No to tahini: it does not fit your record.',
        intent: 'can_i_eat',
        checks: [{ food: 'tahini', check_type: 'allergies', result: 'FAILED', rule: 'R1', text: 'Tahini is linked…' }],
        sources: [{ name: 'Allergen mapping: Sesame', url: 'https://example.org/sesame' }],
      }),
    );
    expect(screen.getByTestId('reply').props.children).toMatch(/^No to tahini/);
    expect(screen.getByText('Allergies: Failed (R1)')).toBeTruthy();
    expect(screen.getByText(/Allergen mapping: Sesame/)).toBeTruthy();
    const [path, options] = mockPost.mock.calls[0];
    expect(path).toBe('/api/v1/assistant/messages');
    expect(Object.keys(options.body).sort()).toEqual(['local_time', 'text']);
  });

  it('saves a record only after Save', async () => {
    const record = { record_type: 'weight' as const, weight_kg: '69.0', at: '2026-12-19T10:00:00+02:00' };
    await say('my weight is 69', reply({ intent: 'record', proposals: [record] as never }));
    expect(screen.getByText('Weight: 69 kg, on 2026-12-19')).toBeTruthy();
    expect(mockRecords).not.toHaveBeenCalled();
    await act(async () => {
      await fireEvent.press(screen.getByTestId('save-records'));
    });
    expect(mockRecords).toHaveBeenCalledWith({ records: [record], key: 'k' });
    expect(screen.getByTestId('saved-note')).toBeTruthy();
    expect(screen.queryByTestId('save-records')).toBeNull();
  });

  it('asks which food is meant, says which amount is missing, and saves only after Save', async () => {
    await say(
      'I ate rice and bread',
      reply({
        intent: 'record',
        meal: {
          meal_type: 'lunch',
          items: [
            { said: 'rice', grams: 150, grams_from: 'user', food: food('1', 'White rice'), options: [] },
            {
              said: 'bread',
              grams: null,
              grams_from: null,
              food: null,
              options: [food('2', 'Pita bread'), food('3', 'Wheat bread')],
            },
          ],
        },
      }),
    );
    expect(screen.queryByTestId('save-meal')).toBeNull();
    expect(screen.getByText('Which “bread”?')).toBeTruthy();
    await fireEvent.press(screen.getByText('Wheat bread'));
    expect(screen.getByText(/You did not say how much: bread\./)).toBeTruthy();
    expect(mockMeal).not.toHaveBeenCalled();
    await act(async () => {
      await fireEvent.press(screen.getByTestId('save-meal'));
    });
    const sent = mockMeal.mock.calls[0][0] as { body: { meal_type: string; items: unknown[] } };
    expect(sent.body.meal_type).toBe('lunch');
    expect(sent.body.items).toEqual([
      { food_id: '1', grams: 150 },
      { food_id: '3', grams: 100 },
    ]);
    expect(screen.getByTestId('saved-note')).toBeTruthy();
  });

  it('asks for a meal once and opens Suggest, and opens other screens', async () => {
    await say(
      'What should I eat?',
      reply({
        actions: [
          { type: 'ask_recommendation', target: 'lunch', label: 'Find a meal' },
          { type: 'open_screen', target: 'allergies', label: 'Open allergies' },
          { type: 'open_screen', target: 'from_the_future', label: 'Unknown' },
        ],
      }),
    );
    expect(mockAsk).not.toHaveBeenCalled();
    await act(async () => {
      await fireEvent.press(screen.getByTestId('ask-meal'));
    });
    expect(mockAsk).toHaveBeenCalledTimes(1);
    expect((mockAsk.mock.calls[0][0] as { body: { meal_type: string } }).body.meal_type).toBe('lunch');
    expect(mockDismissTo).toHaveBeenCalledWith('/suggest');
    await fireEvent.press(screen.getByTestId('open-allergies'));
    expect(mockPush).toHaveBeenCalledWith('/profile/allergies');
    expect(screen.queryByText('Unknown')).toBeNull();
  });

  it('labels a language model answer and sends a tapped suggestion as a message', async () => {
    await say('What is fibre?', reply({ used_llm: true, suggestions: ['What should I eat?'] }));
    expect(screen.getByText('General information')).toBeTruthy();
    mockPost.mockResolvedValueOnce({ data: reply({ reply: 'second' }) });
    await act(async () => {
      await fireEvent.press(screen.getByText('What should I eat?'));
    });
    expect(mockPost.mock.calls[1][1].body.text).toBe('What should I eat?');
    expect(screen.getByText('second')).toBeTruthy();
  });

  it('keeps the message after a failure and tries again', async () => {
    mockPost.mockResolvedValueOnce({ error: 'No connection.' });
    await render(<AssistantScreen />);
    await act(async () => {
      await fireEvent.press(screen.getByText('Can I eat tahini?'));
    });
    expect(screen.getByText('No connection.')).toBeTruthy();
    mockPost.mockResolvedValueOnce({ data: reply({ reply: 'answered' }) });
    await act(async () => {
      await fireEvent.press(screen.getByTestId('retry'));
    });
    expect(screen.getByText('answered')).toBeTruthy();
    expect(mockPost.mock.calls.map((c) => c[1].body.text)).toEqual(['Can I eat tahini?', 'Can I eat tahini?']);
  });
});

describe('assistant rules', () => {
  it('never fills in a food the server was not sure about', () => {
    const meal = {
      meal_type: null,
      items: [{ said: 'bread', grams: null, grams_from: null, food: null, options: [food('2', 'Pita')] }],
    };
    expect(startChoices(meal)).toEqual([null]);
    expect(chosenItems(meal, [null])).toBeNull();
    expect(chosenItems(meal, ['leave_out'])).toEqual([]);
    expect(screenOf('nowhere')).toBeNull();
  });
});
