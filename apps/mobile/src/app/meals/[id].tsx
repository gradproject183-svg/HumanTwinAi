import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { View } from 'react-native';

import { Button, FormError, Notice, SavedNote } from '@/components/form';
import { MealForm, NutrientTable, SourceLink, StatusPill, TotalsSummary } from '@/components/meal';
import { PhotoPreview } from '@/components/photo';
import { Card, Page, Txt } from '@/components/ui';
import { draftFromMeal, mealClock, mealTypeLabel, describeNutrient } from '@/lib/meals';
import { useCorrectMeal, useDeleteMeal, useIdempotencyKey, useMeal } from '@/lib/queries';
import { colors, space } from '@/theme/tokens';

export default function MealScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const router = useRouter();
  const meal = useMeal(id);
  const correct = useCorrectMeal();
  const remove = useDeleteMeal();
  const idem = useIdempotencyKey();
  const [editing, setEditing] = useState(false);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [version, setVersion] = useState<number | null | undefined>(undefined);

  if (meal.isLoading) return <Page intro="Loading…" />;
  if (!meal.data) return <Page intro={meal.error?.message ?? 'Not found.'} />;
  const m = meal.data;

  if (editing) {
    return (
      <Page intro="Your change is saved as a correction. The earlier version stays in the meal's history.">
        <MealForm
          initial={{ meal_type: m.meal_type, when: new Date(m.meal_time), items: draftFromMeal(m) }}
          submitLabel="Save correction"
          busy={correct.isPending}
          error={correct.error?.message}
          onSubmit={async (body) => {
            const r = await correct.mutateAsync({ id: m.meal_id, body, key: idem.key }).catch(() => null);
            if (r) {
              idem.renew();
              setEditing(false);
              setVersion(r.twin_version);
              router.setParams({ id: r.meal.meal_id });
            }
          }}
        />
        <Button title="Cancel" kind="quiet" onPress={() => setEditing(false)} />
      </Page>
    );
  }

  return (
    <Page>
      <SavedNote version={version} />
      <PhotoPreview uri={m.photo_url} />
      <Card testID="meal-detail">
        <Txt variant="title">
          {mealTypeLabel(m.meal_type)} · {mealClock(m)}
        </Txt>
        <Txt variant="caption">{m.local_date}</Txt>
        <StatusPill status={m.status} />
        {m.source === 'photo' ? <Txt variant="caption">From a photo; foods and grams confirmed by you.</Txt> : null}
        {m.source === 'recommendation' ? (
          <Txt variant="caption">From a suggestion you said you ate, with the portions it showed.</Txt>
        ) : null}
        <TotalsSummary totals={m.totals} testID="meal-totals" />
      </Card>
      <Card>
        <Txt variant="heading">Foods</Txt>
        {m.items.map((i) => {
          const e = i.nutrients.nutrients.find((n) => n.key === 'energy_kcal');
          return (
            <View key={i.food_item_id ?? i.food_id} style={{ gap: 2, paddingVertical: space.xs }}>
              <Txt variant="body">{i.name}</Txt>
              <Txt variant="caption">
                {i.unit && i.unit !== 'g' ? `${i.quantity} × ${i.unit} = ${i.grams} g` : `${i.grams} g`}
                {e ? ` · ${describeNutrient(e)}` : ''}
              </Txt>
              <SourceLink url={i.source_url} label={`FoodData Central ${i.fdc_id}`} />
            </View>
          );
        })}
      </Card>
      <Card>
        <Txt variant="heading">All nutrients</Txt>
        <NutrientTable totals={m.totals} />
      </Card>
      {m.history.length > 1 ? (
        <Card testID="meal-history">
          <Txt variant="heading">History</Txt>
          {m.history.map((h) => (
            <View key={h.meal_id} style={{ gap: 2, paddingVertical: space.xs }}>
              <Txt variant="bodySmall" style={{ color: h.meal_id === m.meal_id ? colors.twin : colors.ink }}>
                {new Date(h.entry_time).toLocaleString()} · {h.status}
              </Txt>
              <Txt variant="caption">
                {h.foods.join(', ')} ·{' '}
                {describeNutrient({ value: h.energy_kcal, unit: 'kcal', complete: h.energy_complete })}
              </Txt>
            </View>
          ))}
        </Card>
      ) : null}
      {m.status === 'current' ? (
        <>
          <Button
            testID="simulate-logged-meal"
            title="What if I had eaten..."
            kind="secondary"
            onPress={() =>
              router.push({
                pathname: '/lab',
                params: { entryType: 'logged_meal', entryId: m.meal_id, entryToken: String(Date.now()) },
              })
            }
          />
          <Button testID="edit-meal" title="Correct this meal" kind="secondary" onPress={() => setEditing(true)} />
          {confirmDelete ? (
            <Notice tone="warn">
              <Txt variant="bodySmall">
                Delete this meal? It leaves your totals, and the record stays in your twin history.
              </Txt>
              <Button
                testID="confirm-delete"
                title="Delete meal"
                busy={remove.isPending}
                onPress={async () => {
                  const r = await remove.mutateAsync(m.meal_id).catch(() => null);
                  if (r) router.back();
                }}
              />
              <Button title="Keep it" kind="quiet" onPress={() => setConfirmDelete(false)} />
              <FormError message={remove.error?.message} />
            </Notice>
          ) : (
            <Button testID="delete-meal" title="Delete" kind="quiet" onPress={() => setConfirmDelete(true)} />
          )}
        </>
      ) : null}
    </Page>
  );
}
