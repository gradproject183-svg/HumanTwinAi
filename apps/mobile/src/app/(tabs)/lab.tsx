import { useLocalSearchParams, useRouter } from 'expo-router';
import { ArrowUpDown } from 'lucide-react-native';
import { useState } from 'react';
import { ActivityIndicator, Pressable, StyleSheet, View } from 'react-native';

import { Button, Choice, Field, FormError, Row } from '@/components/form';
import { Card, Screen, Txt } from '@/components/ui';
import { parseRef, refText, timesText, type MealRef } from '@/lib/lab';
import { describeNutrient, findNutrient, foodsSummary, localDate, localIso, mealTypeLabel } from '@/lib/meals';
import { useCatalogue, useComparisons, useIdempotencyKey, useMeals, useSimulate } from '@/lib/queries';
import { colors, fonts, minTouch, radius, space } from '@/theme/tokens';

const DAYS = 7;
const SHOWN = 8;
type Option = { ref: MealRef; name: string; detail: string; search: string };

export default function TwinLabScreen() {
  const params = useLocalSearchParams<{ a?: string; b?: string }>();
  const router = useRouter();
  const [picked, setPicked] = useState<{ from: string; a: MealRef | null; b: MealRef | null }>({
    from: '',
    a: null,
    b: null,
  });
  const [open, setOpen] = useState<'a' | 'b' | null>(null);
  const [today] = useState(() => new Date());
  const meals = useMeals(localDate(new Date(today.getTime() - (DAYS - 1) * 86_400_000)), localDate(today));
  const catalogue = useCatalogue();
  const saved = useComparisons();
  const run = useSimulate();
  const idem = useIdempotencyKey();

  // a link from another screen chooses meals; choices made here are kept until the next such link
  const link = `${params.a ?? ''}|${params.b ?? ''}`;
  let choice = picked;
  if (picked.from !== link) {
    choice = { from: link, a: parseRef(params.a), b: parseRef(params.b) };
    setPicked(choice);
    setOpen(null);
  }

  const logged: Option[] = (meals.data ?? []).map((m) => ({
    ref: { kind: 'logged', id: m.meal_id },
    name: `${mealTypeLabel(m.meal_type)}, ${m.local_date === localDate(today) ? 'today' : m.local_date}`,
    detail: foodsSummary(m, 2),
    search: m.items.map((i) => i.name).join(' '),
  }));
  const dishes: Option[] = (catalogue.data ?? []).map((m) => {
    const energy = findNutrient(m.totals.nutrients, 'energy_kcal');
    return {
      ref: { kind: 'catalogue', id: m.catalogue_meal_id },
      name: m.name,
      detail: energy ? describeNutrient(energy) : '',
      search: `${m.name} ${m.name_ar ?? ''} ${m.cuisine ?? ''} ${m.items.map((i) => i.ingredient).join(' ')}`,
    };
  });
  const find = (r: MealRef | null) =>
    r ? [...logged, ...dishes].find((o) => o.ref.id === r.id && o.ref.kind === r.kind) : undefined;
  const set = (side: 'a' | 'b', ref: MealRef) => {
    setPicked({ ...choice, [side]: ref });
    setOpen(null);
    idem.renew();
    run.reset();
  };
  const same = !!choice.a && refText(choice.a) === refText(choice.b);

  const start = () =>
    run.mutate(
      {
        body: { a: choice.a!, b: choice.b!, times_per_week: 5, weeks: 12, local_time: localIso(new Date()) },
        key: idem.key,
      },
      {
        onSuccess: (s) => {
          idem.renew();
          router.push({ pathname: '/lab/[id]', params: { id: s.scenario_id } });
        },
      },
    );

  const slot = (side: 'a' | 'b', label: string, empty: string) => {
    const option = find(choice[side]);
    const loading = !!choice[side] && !option && (meals.isLoading || catalogue.isLoading);
    const gone = !!choice[side] && !option && !loading;
    return (
      <View style={{ gap: space.sm }}>
        <Pressable
          testID={`slot-${side}`}
          accessibilityRole="button"
          accessibilityState={{ expanded: open === side }}
          onPress={() => setOpen(open === side ? null : side)}
          style={[styles.slot, side === 'b' && styles.slotB]}>
          <Txt variant="caption" style={{ color: colors.ink, fontFamily: fonts.bodySemi }}>
            {label}
          </Txt>
          <Txt variant="body">
            {option?.name ??
              (loading ? 'Loading…' : gone ? (side === 'a' ? 'The meal you opened' : 'The meal you chose') : empty)}
          </Txt>
          {option?.detail ? <Txt variant="caption">{option.detail}</Txt> : null}
        </Pressable>
        {open === side ? (
          <Picker
            logged={logged}
            dishes={dishes}
            first={side === 'a' ? 'logged' : 'catalogue'}
            onPick={(r) => set(side, r)}
          />
        ) : null}
      </View>
    );
  };

  return (
    <Screen
      title="Twin Lab"
      subtitle="What if you ate something else? See the day, the weeks and the blood-sugar load.">
      <Card>
        {slot('a', 'As it is', 'Choose a meal you ate or usually eat')}
        <Pressable
          testID="swap"
          accessibilityRole="button"
          accessibilityLabel="Swap the two meals"
          onPress={() => {
            setPicked({ ...choice, a: choice.b, b: choice.a });
            idem.renew();
          }}
          style={styles.swap}>
          <ArrowUpDown color={colors.twin} size={20} />
        </Pressable>
        {slot('b', 'To try', 'Choose a meal to compare')}
        {same ? <FormError message="Choose two different meals." /> : null}
        <Button
          testID="run"
          title="Compare"
          onPress={start}
          busy={run.isPending}
          disabled={!choice.a || !choice.b || same}
        />
        <FormError message={run.error?.message} />
        <Txt variant="caption">Comparing never changes your meals or your twin.</Txt>
      </Card>

      <Card testID="saved">
        <Txt variant="heading">Saved comparisons</Txt>
        {saved.isLoading ? <ActivityIndicator color={colors.twin} /> : null}
        {saved.isError ? <FormError message="Your saved comparisons could not be loaded." /> : null}
        {saved.data?.length === 0 ? <Txt variant="bodySmall">None yet. Save one from its result.</Txt> : null}
        {saved.data?.map((c) => (
          <Row
            key={c.comparison_id}
            testID={`saved-${c.scenario_id}`}
            title={`${c.original} → ${c.alternative}`}
            detail={`${timesText(c.times_per_week)}, ${c.weeks} weeks · ${new Date(c.saved_at).toLocaleDateString()}`}
            onPress={() => router.push({ pathname: '/lab/[id]', params: { id: c.scenario_id } })}
          />
        ))}
      </Card>
    </Screen>
  );
}

function Picker({
  logged,
  dishes,
  first,
  onPick,
}: {
  logged: Option[];
  dishes: Option[];
  first: MealRef['kind'];
  onPick: (ref: MealRef) => void;
}) {
  const [kind, setKind] = useState<MealRef['kind']>(first === 'logged' && logged.length ? 'logged' : 'catalogue');
  const [q, setQ] = useState('');
  const words = q.trim().toLowerCase();
  const all = (kind === 'logged' ? logged : dishes).filter((o) =>
    `${o.name} ${o.search}`.toLowerCase().includes(words),
  );
  return (
    <View style={styles.picker} testID="picker">
      <Choice
        options={[
          { value: 'logged', label: 'My meals' },
          { value: 'catalogue', label: 'Meal list' },
        ]}
        value={kind}
        onChange={(k) => setKind(k ?? kind)}
      />
      <Field label="Search" value={q} onChangeText={setQ} placeholder="Name or ingredient" testID="picker-search" />
      {all.slice(0, SHOWN).map((o) => (
        <Row
          key={o.ref.id}
          testID={`pick-${o.ref.id}`}
          title={o.name}
          detail={o.detail}
          onPress={() => onPick(o.ref)}
        />
      ))}
      {all.length > SHOWN ? <Txt variant="caption">{all.length - SHOWN} more. Search to narrow the list.</Txt> : null}
      {all.length === 0 ? (
        <Txt variant="bodySmall">
          {kind === 'logged' && !words ? 'No meal logged in the last 7 days.' : 'Nothing matches.'}
        </Txt>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  slot: {
    minHeight: 72,
    borderRadius: radius.button,
    borderWidth: 1.5,
    borderColor: colors.inkSoft,
    borderStyle: 'dashed',
    padding: space.md,
    gap: 2,
    justifyContent: 'center',
  },
  slotB: { borderColor: colors.twin, borderStyle: 'solid' },
  swap: { alignSelf: 'center', width: minTouch, height: minTouch, alignItems: 'center', justifyContent: 'center' },
  picker: { backgroundColor: colors.bg, borderRadius: radius.button, padding: space.md, gap: space.sm },
});
