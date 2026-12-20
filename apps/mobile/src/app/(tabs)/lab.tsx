import { newIdempotencyKey } from '@humantwin/api-client';
import { useQuery } from '@tanstack/react-query';
import { useFocusEffect, useLocalSearchParams, useRouter } from 'expo-router';
import { useCallback, useRef, useState } from 'react';
import { ActivityIndicator, Pressable, View } from 'react-native';

import { Button, Choice, FormError, Notice, Pill, Row } from '@/components/form';
import { MealPicker, loggedChoice } from '@/components/simulation/MealPicker';
import { RunResults } from '@/components/simulation/Results';
import { Card, Screen, Txt } from '@/components/ui';
import { api, unwrap } from '@/lib/api';
import { localDate } from '@/lib/meals';
import { useMeals } from '@/lib/queries';
import {
  canShowOutputs,
  eligibilityFor,
  ELIGIBILITY_TEXT,
  isMock,
  isWorking,
  KIND_OPTIONS,
  useCatalogue,
  useCreateSimulation,
  useSavedComparisons,
  useSaveComparison,
  useSimulationEligibility,
  useSimulationRun,
  type Kind,
  type MealChoice,
  type RunIn,
  type Weeks,
} from '@/lib/simulation';
import { colors, fonts, radius, space } from '@/theme/tokens';

const HORIZONS: { value: '4' | '8' | '12'; label: string }[] = [
  { value: '4', label: '4 weeks' },
  { value: '8', label: '8 weeks' },
  { value: '12', label: '12 weeks' },
];

function MealTile({
  label,
  value,
  onPress,
  disabled,
}: {
  label: string;
  value: MealChoice | null;
  onPress: () => void;
  disabled: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityLabel={`${label}: ${value?.label ?? 'Choose meal'}`}
      disabled={disabled}
      onPress={onPress}
      style={{
        flex: 1,
        minWidth: 130,
        minHeight: 92,
        backgroundColor: colors.bg,
        borderColor: colors.border,
        borderWidth: 1,
        borderRadius: radius.card,
        padding: space.sm,
        gap: space.xs,
      }}>
      <Txt variant="caption" style={{ color: colors.ink }}>
        {label}
      </Txt>
      <Txt variant="body" style={{ fontFamily: fonts.bodySemi }}>
        {value?.label ?? 'Choose a meal'}
      </Txt>
      {value?.detail ? <Txt variant="caption">{value.detail}</Txt> : null}
      <Txt variant="caption" style={{ color: '#087A78' }}>
        {value ? 'Change meal' : '+ Select meal'}
      </Txt>
    </Pressable>
  );
}

function Frequency({ value, onChange, disabled }: { value: number; onChange: (n: number) => void; disabled: boolean }) {
  const [width, setWidth] = useState(0);
  const set = (n: number) => {
    if (!disabled) onChange(Math.max(1, Math.min(21, n)));
  };
  return (
    <View style={{ gap: space.sm }}>
      <Txt variant="body">Frequency · {value} times per week</Txt>
      <Pressable
        accessible
        accessibilityRole="adjustable"
        accessibilityLabel="Times per week"
        accessibilityValue={{ min: 1, max: 21, now: value }}
        accessibilityState={{ disabled }}
        accessibilityActions={[{ name: 'increment' }, { name: 'decrement' }]}
        onAccessibilityAction={(e) => set(value + (e.nativeEvent.actionName === 'increment' ? 1 : -1))}
        onLayout={(e) => setWidth(e.nativeEvent.layout.width)}
        disabled={disabled}
        onPress={(e) => {
          if (width > 0) set(Math.round((e.nativeEvent.locationX / width) * 20) + 1);
        }}
        style={{ minHeight: 44, justifyContent: 'center' }}>
        <View pointerEvents="none" style={{ height: 8, borderRadius: 4, backgroundColor: colors.surfaceAlt }}>
          <View
            style={{ height: 8, borderRadius: 4, backgroundColor: colors.twin, width: `${((value - 1) / 20) * 100}%` }}
          />
          <View
            style={{
              position: 'absolute',
              left: `${((value - 1) / 20) * 100}%`,
              marginLeft: -9,
              top: -5,
              width: 18,
              height: 18,
              borderRadius: 9,
              borderWidth: 2,
              borderColor: colors.surface,
              backgroundColor: colors.ink,
            }}
          />
        </View>
      </Pressable>
      <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', gap: space.sm }}>
        <Button kind="secondary" title="−" disabled={disabled || value === 1} onPress={() => set(value - 1)} />
        <Txt variant="caption">1–21 times per week</Txt>
        <Button kind="secondary" title="+" disabled={disabled || value === 21} onPress={() => set(value + 1)} />
      </View>
    </View>
  );
}

export default function TwinLabScreen() {
  const { entryId, entryType, entryToken } = useLocalSearchParams<{
    entryId?: string;
    entryType?: string;
    entryToken?: string;
  }>();
  const entryKey = entryId && entryType ? `${entryType}:${entryId}:${entryToken ?? ''}` : null;
  const [entryDismissed, setEntryDismissed] = useState<string | null>(null);
  const entry = useQuery({
    queryKey: ['simulation', 'entry', entryType, entryId, entryToken],
    enabled: Boolean(entryId && (entryType === 'logged_meal' || entryType === 'recommendation')),
    queryFn: async (): Promise<MealChoice> => {
      if (entryType === 'logged_meal') {
        const meal = unwrap(await api.GET('/api/v1/meals/{meal_id}', { params: { path: { meal_id: entryId! } } }));
        if (meal.status !== 'current')
          throw new Error('This meal has been corrected or deleted. Choose a current meal.');
        return loggedChoice(meal);
      }
      const rec = unwrap(
        await api.GET('/api/v1/recommendations/{recommendation_id}', {
          params: { path: { recommendation_id: entryId! } },
        }),
      );
      if (rec.status !== 'RELEASED' || !rec.meal)
        throw new Error('This suggestion is no longer available. Choose a meal.');
      return {
        ref: { type: 'recommendation', id: rec.recommendation_id },
        label: rec.meal.name,
        detail: 'Released suggestion',
      };
    },
    staleTime: 0,
    retry: false,
  });

  if (entryKey && entryDismissed !== entryKey && (entry.isLoading || (entry.isFetching && !entry.data))) {
    return (
      <Screen title="Twin Lab">
        <Card>
          <ActivityIndicator color={colors.twin} />
          <Txt variant="caption">Loading selected meal…</Txt>
        </Card>
      </Screen>
    );
  }
  if (entryKey && entryDismissed !== entryKey && entry.isError && !entry.data) {
    return (
      <Screen title="Twin Lab">
        <Card>
          <FormError message={entry.error?.message} />
          <Button kind="secondary" title="Retry linked meal" onPress={() => void entry.refetch()} />
          <Button kind="quiet" title="Choose another meal" onPress={() => setEntryDismissed(entryKey)} />
        </Card>
      </Screen>
    );
  }
  return (
    <LabBuilder
      key={entryKey ?? 'standalone'}
      initialBase={entryDismissed === entryKey ? null : (entry.data ?? null)}
    />
  );
}

function LabBuilder({ initialBase }: { initialBase: MealChoice | null }) {
  const router = useRouter();
  const [kind, setKind] = useState<Kind>('day_effect');
  const [weeks, setWeeks] = useState<Weeks>(4);
  const [times, setTimes] = useState(5);
  const [base, setBase] = useState<MealChoice | null>(initialBase);
  const [alternative, setAlternative] = useState<MealChoice | null>(null);
  const [picking, setPicking] = useState<'A' | 'B' | null>(null);
  const [runId, setRunId] = useState<string | null>(null);
  const [historical, setHistorical] = useState(false);
  const [savedNow, setSavedNow] = useState<string[]>([]);
  const [showSaved, setShowSaved] = useState(false);
  const requestKey = useRef<{ signature: string; key: string } | null>(null);
  const saveKeys = useRef<Record<string, string>>({});
  const touchStart = useRef<{ x: number; y: number } | null>(null);

  const eligibility = useSimulationEligibility();
  const catalogue = useCatalogue();
  const today = localDate(new Date());
  const start = new Date();
  start.setDate(start.getDate() - 6);
  const meals = useMeals(localDate(start), today);
  const create = useCreateSimulation();
  const run = useSimulationRun(runId);
  const comparisons = useSavedComparisons();
  const save = useSaveComparison();
  const resetResult = useCallback(() => {
    setRunId(null);
    setHistorical(false);
    requestKey.current = null;
  }, []);
  const refreshEligibility = eligibility.refetch;
  const refreshMeals = meals.refetch;
  const refreshComparisons = comparisons.refetch;
  useFocusEffect(
    useCallback(() => {
      void refreshEligibility();
      void refreshMeals();
      void refreshComparisons();
    }, [refreshEligibility, refreshMeals, refreshComparisons]),
  );

  const busy = create.isPending || save.isPending;
  const clear = () => {
    resetResult();
    create.reset();
    save.reset();
  };
  const changeChoice = (value: MealChoice) => {
    if (picking === 'A') setBase(value);
    else setAlternative(value);
    setPicking(null);
    clear();
  };
  const swap = () => {
    if (!base || !alternative || busy) return;
    setBase(alternative);
    setAlternative(base);
    clear();
  };

  const level = eligibility.data ? eligibilityFor(eligibility.data, kind) : undefined;
  const mock = eligibility.data?.mock === true;
  // Stub returns not_assessed for level 2. Developers can inspect that fixture only;
  // never override a real eligibility refusal, or enable fixtures in a release build.
  const previewAllowed =
    mock &&
    __DEV__ &&
    level?.ok === false &&
    level.reasons.length > 0 &&
    level.reasons.every((r) => r === 'not_assessed');
  const allowed = Boolean(eligibility.data && (!mock || __DEV__) && (level?.ok || previewAllowed));
  const sameMeal = Boolean(base && alternative && JSON.stringify(base.ref) === JSON.stringify(alternative.ref));
  const pending = !!runId && !run.isError && (run.isLoading || isWorking(run.data));
  const submit = async () => {
    if (!base || !alternative || !allowed || sameMeal || busy || pending || picking) return;
    const body: RunIn = {
      kind,
      base: base.ref,
      alternative: alternative.ref,
      date: base.date ?? today,
      ...(kind === 'weight_trajectory' ? { weeks, times_per_week: times } : {}),
    };
    const signature = JSON.stringify(body);
    if (!requestKey.current || requestKey.current.signature !== signature)
      requestKey.current = { signature, key: newIdempotencyKey() };
    setRunId(null);
    setHistorical(false);
    save.reset();
    try {
      const accepted = await create.mutateAsync({ body, key: requestKey.current.key });
      setRunId(accepted.run_id);
      requestKey.current = null;
    } catch {
      // Preserve request key and meals on retry.
    }
  };

  const saved = run.data
    ? savedNow.includes(run.data.run_id) || comparisons.data?.some((c) => c.run_id === run.data?.run_id)
    : false;
  const stale = !!run.data && !!eligibility.data && run.data.twin_version !== eligibility.data.twin_version;
  const doSave = async () => {
    if (!run.data || !canShowOutputs(run.data) || stale || saved || historical || save.isPending) return;
    const id = run.data.run_id;
    saveKeys.current[id] ??= newIdempotencyKey();
    try {
      await save.mutateAsync({ id, key: saveKeys.current[id] });
      setSavedNow((old) => [...old, id]);
    } catch {
      // Preserve save key for retry; never write to meal or twin endpoints.
    }
  };
  return (
    <Screen title="Twin Lab" subtitle="Compare two hypothetical choices on the same recorded twin state.">
      <Card style={{ backgroundColor: colors.surfaceAlt }}>
        <View style={{ flexDirection: 'row', alignItems: 'center', flexWrap: 'wrap', gap: space.sm }}>
          <Pill text={eligibility.data ? `Twin v${eligibility.data.twin_version}` : 'Twin version pending'} />
          <Pill text="What-if only" />
        </View>
        <Txt variant="heading">Explore a different choice</Txt>
        <Txt variant="bodySmall">A comparison never edits a logged meal or updates your twin.</Txt>
      </Card>
      {eligibility.isLoading ? (
        <Card testID="eligibility-loading">
          <ActivityIndicator color={colors.twin} />
          <Txt variant="caption">Checking model availability…</Txt>
        </Card>
      ) : null}
      {eligibility.isError ? (
        <Card>
          <FormError message={eligibility.error?.message} />
          <Button kind="secondary" title="Retry model availability" onPress={() => void eligibility.refetch()} />
        </Card>
      ) : null}
      {mock ? (
        <Notice tone="warn">
          <Txt variant="bodySmall">
            Development API: eligibility, meal checks and outputs are not clinically assessed.{' '}
            {__DEV__ ? 'Only synthetic previews are available.' : 'Previews are disabled in this build.'}
          </Txt>
        </Notice>
      ) : null}
      <Card>
        <Txt variant="heading">Compare meals</Txt>
        <View
          onTouchStart={(event) => {
            touchStart.current = { x: event.nativeEvent.pageX, y: event.nativeEvent.pageY };
          }}
          onTouchEnd={(event) => {
            const start = touchStart.current;
            touchStart.current = null;
            if (
              start &&
              Math.abs(event.nativeEvent.pageX - start.x) > 45 &&
              Math.abs(event.nativeEvent.pageX - start.x) > 2 * Math.abs(event.nativeEvent.pageY - start.y)
            )
              swap();
          }}
          style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
          <MealTile label="A · Base" value={base} disabled={busy} onPress={() => setPicking('A')} />
          <MealTile label="B · Alternative" value={alternative} disabled={busy} onPress={() => setPicking('B')} />
        </View>
        <Button title="Swap A and B" kind="quiet" onPress={swap} disabled={!base || !alternative || busy} />
        <Txt variant="caption">Comparison date: {base?.date ?? today}</Txt>
        {picking ? (
          <>
            <Txt variant="body" style={{ fontFamily: fonts.bodySemi }}>
              Select meal {picking}
            </Txt>
            <MealPicker
              key={picking}
              meals={meals.data ?? []}
              catalogue={catalogue.data ?? []}
              onPick={changeChoice}
              onCancel={() => setPicking(null)}
              loading={meals.isLoading || catalogue.isLoading}
              error={meals.error?.message ?? catalogue.error?.message}
              onRetry={() => {
                void meals.refetch();
                void catalogue.refetch();
              }}
            />
          </>
        ) : null}
        {sameMeal ? <Notice tone="warn">Select two different meals to compare.</Notice> : null}
      </Card>
      <Card>
        <Choice
          label="Time horizon"
          options={KIND_OPTIONS}
          value={kind}
          onChange={(k) => {
            if (k && k !== kind && !busy) {
              setKind(k);
              clear();
            }
          }}
        />
        {kind === 'weight_trajectory' ? (
          <>
            <Choice
              label="Weeks"
              options={HORIZONS}
              value={String(weeks) as '4' | '8' | '12'}
              onChange={(w) => {
                if (w && !busy) {
                  setWeeks(Number(w) as Weeks);
                  clear();
                }
              }}
            />
            <Frequency
              value={times}
              disabled={busy}
              onChange={(n) => {
                if (n !== times) {
                  setTimes(n);
                  clear();
                }
              }}
            />
          </>
        ) : null}
        {level && !level.ok ? (
          <Notice tone="warn">
            <Txt variant="body" testID="population-gate">
              Model {previewAllowed ? 'not assessed' : 'not applicable'}
            </Txt>
            {level.reasons.map((r, i) => (
              <Txt key={i} variant="bodySmall">
                {ELIGIBILITY_TEXT[r] ?? humanReason(r)}
              </Txt>
            ))}
            {level.reasons.some((r) => r.startsWith('missing_')) ? (
              <Button title="Complete your profile" kind="secondary" onPress={() => router.push('/profile/about')} />
            ) : null}
          </Notice>
        ) : null}
        <Button
          testID="simulate"
          title={mock ? 'Run development preview' : 'Compare choices'}
          onPress={() => void submit()}
          disabled={!base || !alternative || sameMeal || !allowed || pending || !!picking}
          busy={create.isPending}
        />
        {create.error ? <FormError message={create.error.message} /> : null}
      </Card>
      {historical ? (
        <Notice>Saved comparison · historical result. The selected meals above are a separate new comparison.</Notice>
      ) : null}
      {runId && run.isLoading ? (
        <Card testID="run-loading">
          <ActivityIndicator color={colors.twin} />
          <Txt variant="bodySmall">Loading comparison…</Txt>
        </Card>
      ) : null}
      {runId && run.isError ? (
        <Card>
          <FormError message={run.error?.message} />
          <Button title="Retry loading result" kind="secondary" onPress={() => void run.refetch()} />
        </Card>
      ) : null}
      {run.data && !run.isError ? (
        <>
          <RunResults key={run.data.run_id} run={run.data} stale={stale} />
          {isWorking(run.data) ? (
            <Card>
              <ActivityIndicator color={colors.twin} />
              <Button kind="quiet" title="Check run status" onPress={() => void run.refetch()} />
              <Button kind="quiet" title="Leave comparison" onPress={clear} />
            </Card>
          ) : null}
          {run.data.status === 'error' && !historical ? (
            <Button title="Retry comparison" kind="secondary" onPress={() => void submit()} />
          ) : null}
          {canShowOutputs(run.data) && !historical && !stale ? (
            <Card>
              <Button
                title={
                  saved ? 'Comparison saved' : isMock(run.data) ? 'Save development comparison' : 'Save comparison'
                }
                testID="save-comparison"
                onPress={() => void doSave()}
                disabled={Boolean(saved) || create.isPending}
                busy={save.isPending}
              />
              <FormError message={save.error?.message} />
              {saved ? (
                <Txt variant="caption">Saved separately from the twin. No meal records were changed.</Txt>
              ) : null}
            </Card>
          ) : null}
        </>
      ) : null}
      <Card>
        <Txt variant="heading">Saved comparisons</Txt>
        <Button
          kind="secondary"
          title={showSaved ? 'Hide saved comparisons' : 'View saved comparisons'}
          onPress={() => setShowSaved(!showSaved)}
        />
        {showSaved ? (
          <>
            {comparisons.isLoading ? <ActivityIndicator color={colors.twin} /> : null}
            {comparisons.isError ? (
              <>
                <FormError message={comparisons.error?.message} />
                <Button title="Retry saved comparisons" onPress={() => void comparisons.refetch()} kind="quiet" />
              </>
            ) : null}
            {!comparisons.isLoading && comparisons.data?.length === 0 ? (
              <Txt variant="caption">You have no saved comparisons.</Txt>
            ) : null}
            {comparisons.data?.map((c) => (
              <Row
                key={c.comparison_id}
                title={c.mock ? 'Development comparison' : 'Saved comparison'}
                detail={new Date(c.created_at).toLocaleString()}
                onPress={() => {
                  if (busy) return;
                  setRunId(c.run_id);
                  setHistorical(true);
                  create.reset();
                  save.reset();
                }}
              />
            ))}
          </>
        ) : null}
        {historical ? <Button kind="quiet" title="Return to a new comparison" onPress={clear} /> : null}
      </Card>
    </Screen>
  );
}

function humanReason(reason: string) {
  return reason.replace(/_/g, ' ');
}
