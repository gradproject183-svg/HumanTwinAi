/**
 * Meal entry and display (INC-02): food search, item rows with grams or household portions, nutrient lists that keep
 * unknown values unknown, and the meal form shared by "add" and "correct".
 */
import type { FoodHit, Meal, MealIn, Nutrient, Totals } from '@humantwin/api-client';
import { Minus, Plus, X } from 'lucide-react-native';
import { useEffect, useMemo, useState, type ReactNode } from 'react';
import { Linking, Pressable, StyleSheet, TextInput, View } from 'react-native';

import { Button, Choice, Field, FormError, Notice, Pill } from '@/components/form';
import { Card, Txt } from '@/components/ui';
import {
  MEAL_TYPES,
  describeNutrient,
  findNutrient,
  foodsSummary,
  guessMealType,
  itemGrams,
  itemToBody,
  localDate,
  localIso,
  localTime,
  mealClock,
  mealTypeLabel,
  parseLocal,
  shortName,
  stepItem,
  validItems,
  type DraftItem,
  type MealType,
} from '@/lib/meals';
import { useFood, useFoodSearch, usePreview } from '@/lib/queries';
import { colors, fonts, minTouch, radius, space } from '@/theme/tokens';

export const HEADLINE = ['protein', 'carbohydrate', 'fat'] as const;

/** Energy as the big number, then protein, carbohydrate and fat. "at least" / "unknown" when values are missing. */
export function TotalsSummary({ totals, testID }: { totals: Totals | undefined; testID?: string }) {
  const energy = findNutrient(totals?.nutrients, 'energy_kcal');
  return (
    <View testID={testID} style={{ gap: space.xs }}>
      <Txt variant="number" testID={testID ? `${testID}-energy` : undefined}>
        {energy ? describeNutrient(energy) : '—'}
      </Txt>
      <View style={styles.macros}>
        {HEADLINE.map((k) => {
          const n = findNutrient(totals?.nutrients, k);
          return n ? (
            <Txt key={k} variant="caption">
              {n.label} {describeNutrient(n)}
            </Txt>
          ) : null;
        })}
      </View>
      {totals && !totals.complete ? <MissingNote nutrients={totals.nutrients} /> : null}
    </View>
  );
}

function MissingNote({ nutrients }: { nutrients: Nutrient[] }) {
  const foods = [...new Set(nutrients.flatMap((n) => n.missing_from))];
  if (!foods.length) return null;
  return (
    <Txt variant="caption" testID="missing-note">
      Some values are unknown: FoodData Central has no figure for some nutrients in {foods.map(shortName).join(', ')}.
      Totals marked “at least” count only the known part.
    </Txt>
  );
}

/** Every nutrient row with its amount, "at least …" or "unknown", and which foods lack a value. */
export function NutrientTable({ totals }: { totals: Totals }) {
  return (
    <View testID="nutrient-table">
      {totals.nutrients.map((n) => (
        <View key={n.key} style={styles.nutrientRow}>
          <View style={{ flex: 1 }}>
            <Txt variant="bodySmall" style={{ color: colors.ink }}>
              {n.label}
            </Txt>
            {n.missing_from.length ? (
              <Txt variant="caption">No value for {n.missing_from.map(shortName).join(', ')}</Txt>
            ) : null}
          </View>
          <Txt variant="bodySmall" style={n.value === null ? styles.unknown : styles.amount}>
            {describeNutrient(n)}
          </Txt>
        </View>
      ))}
    </View>
  );
}

export function MealCard({ meal, onPress }: { meal: Meal; onPress: () => void }) {
  const energy = findNutrient(meal.totals.nutrients, 'energy_kcal');
  return (
    <Pressable testID={`meal-${meal.meal_id}`} accessibilityRole="button" onPress={onPress} style={styles.mealRow}>
      <View style={{ flex: 1, gap: 2 }}>
        <Txt variant="body">
          {mealTypeLabel(meal.meal_type)} · {mealClock(meal)}
        </Txt>
        <Txt variant="caption" numberOfLines={2}>
          {foodsSummary(meal)}
        </Txt>
      </View>
      <Txt variant="bodySmall" style={styles.amount}>
        {energy ? describeNutrient(energy) : ''}
      </Txt>
    </Pressable>
  );
}

const MATCH_NOTE: Record<FoodHit['match'], string | null> = {
  fdc_id: 'FDC id',
  alias: null,
  name: null,
  similar: 'similar name',
};

/** Search FoodData Central (English, Arabic or Egyptian names, or an FDC id). Never guesses an unknown name. */
export function FoodSearch({ onPick }: { onPick: (hit: FoodHit) => void }) {
  const [q, setQ] = useState('');
  const [debounced, setDebounced] = useState('');
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 300);
    return () => clearTimeout(t);
  }, [q]);
  const search = useFoodSearch(debounced);
  const active = q.trim().length >= 2 && debounced.length >= 2;
  const state = active && search.data ? { hits: search.data.results, message: search.data.message } : null;
  const busy = q.trim().length >= 2 && (q.trim() !== debounced || search.isFetching);

  return (
    <View style={{ gap: space.sm }}>
      <TextInput
        testID="food-search"
        accessibilityLabel="Search foods"
        value={q}
        onChangeText={setQ}
        placeholder="Search a food: rice, فول, ta'meya or an FDC id"
        placeholderTextColor={colors.grey}
        autoCorrect={false}
        style={styles.input}
      />
      {busy ? <Txt variant="caption">Searching…</Txt> : null}
      {active && search.error ? <FormError message={search.error.message} /> : null}
      {state?.message ? (
        <Notice tone={state.hits.length ? 'info' : 'warn'}>
          <Txt variant="bodySmall" testID="search-message">
            {state.message}
          </Txt>
        </Notice>
      ) : null}
      {state?.hits.map((h) => (
        <Pressable
          key={h.food_id}
          testID={`hit-${h.fdc_id}`}
          accessibilityRole="button"
          accessibilityLabel={`Add ${h.name}`}
          onPress={() => {
            onPick(h);
            setQ('');
          }}
          style={styles.hit}>
          <View style={{ flex: 1, gap: 2 }}>
            <Txt variant="bodySmall" style={{ color: colors.ink }}>
              {h.name}
            </Txt>
            {h.matched_alias && h.matched_alias.toLowerCase() !== h.name.toLowerCase() ? (
              <Txt variant="caption" style={{ color: colors.twin }}>
                {h.matched_alias}
              </Txt>
            ) : null}
            <Txt variant="caption" style={{ writingDirection: 'ltr' }}>
              {[
                h.energy_kcal_per_100g === null
                  ? 'energy unknown'
                  : `${Math.round(h.energy_kcal_per_100g)} kcal / 100 g`,
                `FDC ${h.fdc_id}`,
                MATCH_NOTE[h.match],
              ]
                .filter(Boolean)
                .join(' · ')}
            </Txt>
          </View>
          <Plus color={colors.twin} size={20} />
        </Pressable>
      ))}
    </View>
  );
}

/** One food in the meal: grams stepper or a household portion from FDC, and remove. `children` adds notes. */
export function ItemRow({
  item,
  index,
  onChange,
  onRemove,
  removeLabel,
  children,
}: {
  item: DraftItem;
  index: number;
  onChange: (item: DraftItem) => void;
  onRemove: () => void;
  removeLabel?: string;
  children?: ReactNode;
}) {
  const food = useFood(item.food_id);
  const portions = food.data?.portions.slice(0, 4) ?? [];
  const [text, setText] = useState<string | null>(null); // what the user is typing; null shows the stored grams
  const step = (direction: 1 | -1) => {
    setText(null);
    onChange(stepItem(item, direction));
  };
  return (
    <View style={styles.item} testID={`item-${index}`}>
      <View style={styles.itemHead}>
        <Txt variant="body" style={{ flex: 1 }}>
          {item.name}
        </Txt>
        <Pressable
          accessibilityRole="button"
          accessibilityLabel={removeLabel ?? `Remove ${item.name}`}
          onPress={onRemove}
          style={styles.iconButton}>
          <X color={colors.inkSoft} size={18} />
        </Pressable>
      </View>
      {children}
      <View style={styles.stepper}>
        <Pressable
          testID={`minus-${index}`}
          accessibilityRole="button"
          accessibilityLabel="Less"
          onPress={() => step(-1)}
          style={styles.iconButton}>
          <Minus color={colors.twin} size={20} />
        </Pressable>
        {item.portion ? (
          <Txt variant="body" style={styles.amountText} testID={`amount-${index}`}>
            {item.portion.quantity} × {item.portion.label} = {itemGrams(item)} g
          </Txt>
        ) : (
          <View style={styles.gramsBox}>
            <TextInput
              testID={`grams-${index}`}
              accessibilityLabel={`Grams of ${item.name}`}
              keyboardType="decimal-pad"
              value={text ?? String(item.grams)}
              onBlur={() => setText(null)}
              onChangeText={(t) => {
                setText(t);
                const n = Number(t.replace(',', '.'));
                if (t.trim() && Number.isFinite(n)) onChange({ ...item, grams: n });
              }}
              style={styles.gramsInput}
            />
            <Txt variant="body">g</Txt>
          </View>
        )}
        <Pressable
          testID={`plus-${index}`}
          accessibilityRole="button"
          accessibilityLabel="More"
          onPress={() => step(1)}
          style={styles.iconButton}>
          <Plus color={colors.twin} size={20} />
        </Pressable>
      </View>
      {portions.length ? (
        <View style={styles.portions}>
          <Pressable
            accessibilityRole="radio"
            accessibilityState={{ checked: !item.portion }}
            onPress={() => onChange({ ...item, grams: itemGrams(item), portion: undefined })}
            style={[styles.portionChip, !item.portion && styles.portionOn]}>
            <Txt variant="caption" style={!item.portion ? styles.portionTextOn : undefined}>
              grams
            </Txt>
          </Pressable>
          {portions.map((p) => {
            const on = item.portion?.portion_id === p.portion_id;
            return (
              <Pressable
                key={p.portion_id}
                accessibilityRole="radio"
                accessibilityState={{ checked: on }}
                onPress={() =>
                  onChange({
                    ...item,
                    portion: { portion_id: p.portion_id, label: p.label, gram_weight: p.gram_weight, quantity: 1 },
                  })
                }
                style={[styles.portionChip, on && styles.portionOn]}>
                <Txt variant="caption" style={on ? styles.portionTextOn : undefined}>
                  {p.label} ({Math.round(p.gram_weight)} g)
                </Txt>
              </Pressable>
            );
          })}
        </View>
      ) : null}
    </View>
  );
}

export type MealFormInitial = { meal_type: MealType | null; when: Date; items: DraftItem[] };

/**
 * Meal type, time, foods and amounts, a live nutrient preview, then confirm. Saving the confirmed meal is what makes a
 * new twin version; nothing is saved while editing.
 */
export function MealForm({
  initial,
  submitLabel,
  busy,
  error,
  question,
  onSubmit,
}: {
  initial?: MealFormInitial;
  submitLabel: string;
  busy: boolean;
  error?: string | null;
  /** The allergy question the server wants answered before it saves these foods, if any. */
  question?: string | null;
  onSubmit: (body: MealIn) => void;
}) {
  const start = useMemo(() => initial?.when ?? new Date(), [initial]);
  const [mealType, setMealType] = useState<MealType | null>(initial?.meal_type ?? guessMealType(start.getHours()));
  const [date, setDate] = useState(localDate(start));
  const [time, setTime] = useState(localTime(start));
  const [items, setItems] = useState<DraftItem[]>(initial?.items ?? []);
  const [touched, setTouched] = useState(false);
  const [askedFor, setAskedFor] = useState<DraftItem[] | null>(null); // changed foods need the question again

  const [openedAt] = useState(Date.now);
  const when = parseLocal(date, time);
  const future = when !== null && when.getTime() > openedAt + 10 * 60 * 1000;
  const ok = validItems(items);
  const body = useMemo(() => items.map(itemToBody), [items]);
  const preview = usePreview(body, ok);

  const timeError =
    touched && !when ? 'Use the format YYYY-MM-DD and HH:MM.' : future ? 'This time is in the future.' : null;

  const asking = !!question && askedFor === items;

  const submit = (allergyConfirmed: boolean) => {
    setTouched(true);
    if (!when || !ok || future) return;
    setAskedFor(items);
    onSubmit({
      meal_time: localIso(when),
      meal_type: mealType,
      items: body,
      allergy_confirmed: allergyConfirmed,
      confirm_new: false,
    });
  };

  return (
    <View style={{ gap: space.md }}>
      <Choice label="Meal" options={MEAL_TYPES} value={mealType} onChange={setMealType} clearable />
      <View style={{ flexDirection: 'row', gap: space.sm }}>
        <View style={{ flex: 3 }}>
          <Field label="Date" value={date} onChangeText={setDate} placeholder="YYYY-MM-DD" testID="meal-date" />
        </View>
        <View style={{ flex: 2 }}>
          <Field label="Time" value={time} onChangeText={setTime} placeholder="HH:MM" testID="meal-time" />
        </View>
      </View>
      {timeError ? <FormError message={timeError} /> : null}

      <Card>
        <Txt variant="heading">Foods</Txt>
        {items.length === 0 ? <Txt variant="bodySmall">Add each food you ate, then set the amount.</Txt> : null}
        {items.map((item, i) => (
          <ItemRow
            key={`${item.food_id}-${i}`}
            item={item}
            index={i}
            onChange={(next) => setItems(items.map((x, j) => (j === i ? next : x)))}
            onRemove={() => setItems(items.filter((_, j) => j !== i))}
          />
        ))}
        <FoodSearch
          onPick={(h) => setItems([...items, { food_id: h.food_id, name: h.name, fdc_id: h.fdc_id, grams: 100 }])}
        />
      </Card>

      {ok ? (
        <Card testID="preview">
          <Txt variant="heading">Nutrients</Txt>
          <Txt variant="caption">Calculated from FoodData Central per 100 g values. Not saved yet.</Txt>
          {preview.data ? <TotalsSummary totals={preview.data.totals} testID="preview-totals" /> : null}
          {preview.error ? <FormError message={preview.error.message} /> : null}
          {preview.isFetching && !preview.data ? <Txt variant="caption">Calculating…</Txt> : null}
        </Card>
      ) : null}

      <FormError message={error} />
      {asking ? (
        <Notice tone="warn">
          <Txt variant="bodySmall" testID="allergy-confirm">
            {question}
          </Txt>
          <Button testID="allergy-yes" title="Yes, I checked. Save the meal" busy={busy} onPress={() => submit(true)} />
          <Button title="Let me check the foods" kind="quiet" onPress={() => setAskedFor(null)} />
        </Notice>
      ) : (
        <Button
          testID="save-meal"
          title={submitLabel}
          busy={busy}
          disabled={!ok || future}
          onPress={() => submit(false)}
        />
      )}
    </View>
  );
}

export function SourceLink({ url, label }: { url: string; label: string }) {
  return (
    <Pressable accessibilityRole="link" onPress={() => Linking.openURL(url)} style={{ minHeight: 32 }}>
      <Txt variant="caption" style={{ color: colors.twin }}>
        {label} ↗
      </Txt>
    </Pressable>
  );
}

export function StatusPill({ status }: { status: 'current' | 'replaced' | 'deleted' }) {
  if (status === 'current') return <Pill text="Current" tone="ok" />;
  return <Pill text={status === 'replaced' ? 'Replaced by a correction' : 'Deleted'} tone="neutral" />;
}

const styles = StyleSheet.create({
  macros: { flexDirection: 'row', flexWrap: 'wrap', columnGap: space.md },
  nutrientRow: {
    flexDirection: 'row',
    alignItems: 'center',
    paddingVertical: space.xs,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: space.sm,
  },
  amount: { color: colors.ink, fontFamily: fonts.bodySemi },
  unknown: { color: colors.grey, fontStyle: 'italic' },
  mealRow: {
    flexDirection: 'row',
    alignItems: 'center',
    minHeight: 56,
    paddingVertical: space.sm,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
    gap: space.sm,
  },
  input: {
    minHeight: minTouch,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.button,
    paddingHorizontal: space.md,
    backgroundColor: colors.surface,
    fontFamily: fonts.body,
    fontSize: 17,
    color: colors.ink,
  },
  hit: {
    flexDirection: 'row',
    alignItems: 'center',
    gap: space.sm,
    minHeight: minTouch,
    paddingVertical: space.xs,
    borderBottomWidth: StyleSheet.hairlineWidth,
    borderBottomColor: colors.border,
  },
  item: { backgroundColor: colors.bg, borderRadius: radius.button, padding: space.sm, gap: space.xs },
  itemHead: { flexDirection: 'row', alignItems: 'center' },
  iconButton: { width: minTouch, height: minTouch, alignItems: 'center', justifyContent: 'center' },
  stepper: { flexDirection: 'row', alignItems: 'center', gap: space.xs },
  amountText: { flex: 1, textAlign: 'center' },
  gramsBox: { flex: 1, flexDirection: 'row', alignItems: 'center', justifyContent: 'center', gap: space.xs },
  gramsInput: {
    minWidth: 80,
    minHeight: minTouch,
    textAlign: 'center',
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radius.button,
    backgroundColor: colors.surface,
    fontFamily: fonts.bodySemi,
    fontSize: 17,
    color: colors.ink,
  },
  portions: { flexDirection: 'row', flexWrap: 'wrap', gap: space.xs },
  portionChip: {
    minHeight: 36,
    paddingHorizontal: space.sm,
    borderRadius: radius.chip,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
    justifyContent: 'center',
  },
  portionOn: { backgroundColor: colors.food, borderColor: colors.food },
  portionTextOn: { color: colors.ink, fontFamily: fonts.bodySemi },
});
