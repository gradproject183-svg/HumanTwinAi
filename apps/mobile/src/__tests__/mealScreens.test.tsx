import { describe, expect, it, jest } from '@jest/globals';
import type { FoodSearch, MealPreview, Totals, TwinChange } from '@humantwin/api-client';
import { fireEvent, render, screen } from '@testing-library/react-native';

// jest.mock calls below are hoisted above these imports by babel-jest.
import { MealForm, NutrientTable, TotalsSummary } from '@/components/meal';
import { describeChange } from '@/components/twin';

jest.mock('expo-router', () => ({ useRouter: () => ({ push: jest.fn() }) }));

const mockN = (key: string, label: string, unit: string, value: number | null, missing: string[] = []) => ({
  key,
  label,
  unit,
  value,
  complete: missing.length === 0,
  missing_from: missing,
});

const partial: Totals = {
  complete: false,
  nutrients: [
    mockN('energy_kcal', 'Energy', 'kcal', 195, ['Oil, canola']),
    mockN('protein', 'Protein', 'g', 4, ['Oil, canola']),
    mockN('carbohydrate', 'Carbohydrate', 'g', 42.3, ['Oil, canola']),
    mockN('fat', 'Fat', 'g', 9.9),
    mockN('vitamin_d', 'Vitamin D', 'µg', null, ['Rice, white', 'Oil, canola']),
  ],
};

const mockSearchResult: FoodSearch = {
  query: 'فول',
  message: null,
  results: [
    {
      food_id: 'food-fava',
      fdc_id: '173753',
      name: 'Broadbeans (fava beans), mature seeds, cooked, boiled, without salt',
      data_type: 'sr_legacy_food',
      category: 'Legumes and Legume Products',
      energy_kcal_per_100g: 110,
      match: 'alias',
      matched_alias: 'فول',
    },
  ],
};
const mockNotFound: FoodSearch = {
  query: 'xyz',
  message: 'Not found. Try another name or the FDC id, or ask the team to add this food.',
  results: [],
};
const mockPreview: MealPreview = {
  items: [],
  totals: {
    complete: true,
    nutrients: [mockN('energy_kcal', 'Energy', 'kcal', 220), mockN('protein', 'Protein', 'g', 15.2)],
  },
};

jest.mock('@/lib/queries', () => ({
  useFoodSearch: (q: string) => ({
    data: q === 'فول' ? mockSearchResult : q.length >= 2 ? mockNotFound : undefined,
    isFetching: false,
    error: null,
  }),
  useFood: () => ({ data: { portions: [{ portion_id: 'cup', label: '1 cup', gram_weight: 170 }] } }),
  usePreview: (items: unknown[], enabled: boolean) => ({
    data: enabled && items.length ? mockPreview : undefined,
    isFetching: false,
    error: null,
  }),
}));

describe('nutrient display', () => {
  it('marks partial totals "at least" and unknown as unknown, never 0', async () => {
    await render(<TotalsSummary totals={partial} testID="t" />);
    expect(screen.getByTestId('t-energy').props.children).toBe('at least 195 kcal');
    expect(screen.getByText('Fat 9.9 g')).toBeTruthy();
    expect(screen.getByTestId('missing-note')).toBeTruthy();
  });

  it('lists which foods have no value', async () => {
    await render(<NutrientTable totals={partial} />);
    expect(screen.getByText('unknown')).toBeTruthy();
    expect(screen.getByText('No value for Rice, white, Oil, canola')).toBeTruthy();
    expect(screen.queryByText(/^0(\.0)? µg$/)).toBeNull();
  });
});

describe('MealForm', () => {
  it('searches (Arabic too), adds a food with a portion and sends the meal', async () => {
    jest.useFakeTimers();
    const onSubmit = jest.fn();
    await render(<MealForm submitLabel="Confirm meal" busy={false} onSubmit={onSubmit} />);
    await fireEvent.changeText(screen.getByTestId('food-search'), 'فول');
    jest.advanceTimersByTime(400);
    await fireEvent.press(await screen.findByTestId('hit-173753'));
    expect(screen.getByTestId('grams-0').props.value).toBe('100');
    await fireEvent.press(screen.getByText('1 cup (170 g)'));
    expect(screen.getByTestId('amount-0').props.children.join('')).toBe('1 × 1 cup = 170 g');
    expect(screen.getByTestId('preview-totals-energy').props.children).toBe('220 kcal');
    await fireEvent.press(screen.getByTestId('save-meal'));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ items: [{ food_id: 'food-fava', portion_id: 'cup', quantity: 1 }] }),
    );
    const body = onSubmit.mock.calls[0][0] as { meal_time: string };
    expect(body.meal_time).toMatch(/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:00[+-]\d{2}:\d{2}$/);
    jest.useRealTimers();
  });

  it('asks the allergy question, sends the answer, and asks again when the foods change', async () => {
    const onSubmit = jest.fn();
    const initial = {
      meal_type: null,
      when: new Date(2026, 0, 2, 12, 0),
      items: [{ food_id: 'pb', name: 'Peanut butter', fdc_id: '172470', grams: 30 }],
    };
    const form = (question: string | null) => (
      <MealForm initial={initial} submitLabel="Confirm meal" busy={false} question={question} onSubmit={onSubmit} />
    );
    const view = await render(form(null));
    await fireEvent.press(screen.getByTestId('save-meal'));
    expect(onSubmit).toHaveBeenLastCalledWith(expect.objectContaining({ allergy_confirmed: false }));

    await view.rerender(form('These foods may contain Peanut.'));
    expect(screen.getByTestId('allergy-confirm').props.children).toBe('These foods may contain Peanut.');
    expect(screen.queryByTestId('save-meal')).toBeNull();
    await fireEvent.press(screen.getByTestId('allergy-yes'));
    expect(onSubmit).toHaveBeenLastCalledWith(expect.objectContaining({ allergy_confirmed: true }));

    await fireEvent.press(screen.getByTestId('plus-0'));
    expect(screen.queryByTestId('allergy-yes')).toBeNull();
    await fireEvent.press(screen.getByTestId('save-meal'));
    expect(onSubmit).toHaveBeenLastCalledWith(expect.objectContaining({ allergy_confirmed: false }));
  });

  it('says "not found" for unknown names and cannot save without foods', async () => {
    jest.useFakeTimers();
    const onSubmit = jest.fn();
    await render(<MealForm submitLabel="Confirm meal" busy={false} onSubmit={onSubmit} />);
    await fireEvent.changeText(screen.getByTestId('food-search'), 'xyz');
    jest.advanceTimersByTime(400);
    expect((await screen.findByTestId('search-message')).props.children).toMatch(/^Not found/);
    await fireEvent.press(screen.getByTestId('save-meal'));
    expect(onSubmit).not.toHaveBeenCalled();
    jest.useRealTimers();
  });
});

describe('twin history for meals', () => {
  it('describes intake changes per day', () => {
    const change: TwinChange = {
      section: 'intake',
      change: 'changed',
      label: '2026-12-17',
      before: { meals: 1, energy_kcal: '187.0', complete: false },
      after: { meals: 2, energy_kcal: '1450.4', complete: true },
    };
    expect(describeChange(change)).toMatch(/: 1 meal, at least 187 kcal → 2 meals, 1,450 kcal$/);
    expect(describeChange({ ...change, change: 'removed', after: null })).toMatch(/: no meals$/);
  });
});
