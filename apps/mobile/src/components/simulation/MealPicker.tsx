import type { CatalogueMeal, Meal } from '@humantwin/api-client';
import { useState } from 'react';
import { View } from 'react-native';

import { Button, Choice, Field, Row } from '@/components/form';
import { FoodSearch, ItemRow } from '@/components/meal';
import { Txt } from '@/components/ui';
import { itemGrams, mealClock, mealTypeLabel, validItems, type DraftItem } from '@/lib/meals';
import type { MealChoice } from '@/lib/simulation';
import { space } from '@/theme/tokens';

export const loggedChoice = (m: Meal): MealChoice => ({
  ref: { type: 'logged_meal', id: m.meal_id },
  label: m.items.map((i) => i.name).join(', ') || mealTypeLabel(m.meal_type),
  detail: `${m.local_date ?? 'Unknown date'} · ${mealTypeLabel(m.meal_type)} · ${mealClock(m)}`,
  date: m.local_date ?? undefined,
});
export const catalogueChoice = (m: CatalogueMeal): MealChoice => ({
  ref: { type: 'catalogue_meal', id: m.catalogue_meal_id },
  label: m.name,
  detail: [m.cuisine, m.reviewed ? 'Reviewed catalogue' : 'Draft catalogue'].filter(Boolean).join(' · '),
});

export function MealPicker({
  meals,
  catalogue,
  onPick,
  onCancel,
  loading,
  error,
  onRetry,
}: {
  meals: Meal[];
  catalogue: CatalogueMeal[];
  onPick: (meal: MealChoice) => void;
  onCancel: () => void;
  loading: boolean;
  error?: string;
  onRetry: () => void;
}) {
  const [mode, setMode] = useState<'catalogue' | 'logged' | 'custom'>('catalogue');
  const [search, setSearch] = useState('');
  const [items, setItems] = useState<DraftItem[]>([]);
  const list =
    mode === 'catalogue'
      ? catalogue.map(catalogueChoice)
      : meals.filter((m) => m.status === 'current').map(loggedChoice);
  const filtered = list.filter((m) =>
    `${m.label} ${m.detail ?? ''}`.toLowerCase().includes(search.trim().toLowerCase()),
  );
  return (
    <View style={{ gap: space.md }}>
      <Choice
        options={[
          { value: 'catalogue', label: 'Catalogue' },
          { value: 'logged', label: 'Logged' },
          { value: 'custom', label: 'Build a meal' },
        ]}
        value={mode}
        onChange={(m) => {
          if (m) {
            setMode(m);
            setSearch('');
          }
        }}
      />
      {mode === 'custom' ? (
        <>
          <Txt variant="bodySmall">
            Choose foods and confirm the amounts for this hypothetical meal. Nothing is logged.
          </Txt>
          <FoodSearch
            onPick={(h) =>
              setItems((old) => [...old, { food_id: h.food_id, name: h.name, fdc_id: h.fdc_id, grams: 100 }])
            }
          />
          {items.map((item, i) => (
            <ItemRow
              key={`${item.food_id}-${i}`}
              item={item}
              index={i}
              onChange={(next) => setItems((old) => old.map((v, j) => (j === i ? next : v)))}
              onRemove={() => setItems((old) => old.filter((_, j) => j !== i))}
            />
          ))}
          <Button
            title="Use this meal"
            disabled={!validItems(items) || items.length > 100}
            onPress={() =>
              onPick({
                ref: { type: 'custom', items: items.map((i) => ({ food_id: i.food_id, grams: itemGrams(i) })) },
                label: items.map((i) => i.name).join(', '),
                detail: 'Hypothetical meal',
              })
            }
          />
        </>
      ) : (
        <>
          <Field label="Find a meal" value={search} onChangeText={setSearch} placeholder="Search meal name" />
          {loading ? <Txt variant="caption">Loading meals…</Txt> : null}
          {error ? (
            <>
              <Txt variant="bodySmall">{error}</Txt>
              <Button kind="secondary" title="Retry meal list" onPress={onRetry} />
            </>
          ) : null}
          {!loading && !error && !filtered.length ? <Txt variant="bodySmall">No matching meals.</Txt> : null}
          {filtered.map((m) => (
            <Row
              key={m.ref.type === 'custom' ? m.label : m.ref.id}
              title={m.label}
              detail={m.detail}
              onPress={() => onPick(m)}
            />
          ))}
        </>
      )}
      <Button title="Cancel selection" kind="quiet" onPress={onCancel} />
    </View>
  );
}
