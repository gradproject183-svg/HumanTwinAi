import type { Simulation } from '@humantwin/api-client';
import { useLocalSearchParams, useRouter } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator } from 'react-native';

import { Button, Choice, FormError, Notice } from '@/components/form';
import { DayPanel, LoadPanel, MealSide, WeightPanel } from '@/components/lab';
import { Card, Page, Txt } from '@/components/ui';
import { refText, type Weeks } from '@/lib/lab';
import { useIdempotencyKey, useSaveComparison, useSimulation } from '@/lib/queries';
import { colors } from '@/theme/tokens';

export default function SimulationScreen() {
  const { id } = useLocalSearchParams<{ id: string }>();
  const sim = useSimulation(id);
  if (sim.isLoading) return <Page intro="Loading…" />;
  if (!sim.data)
    return (
      <Page>
        <FormError message={sim.error?.message ?? 'This comparison could not be loaded.'} />
        <Button kind="secondary" title="Try again" onPress={() => void sim.refetch()} />
      </Page>
    );
  return <Result key={id} sim={sim.data} />;
}

type Tab = 'day' | 'weeks' | 'load';

function Result({ sim }: { sim: Simulation }) {
  const router = useRouter();
  const save = useSaveComparison();
  const idem = useIdempotencyKey();
  const [tab, setTab] = useState<Tab>('day');
  const [times, setTimes] = useState(sim.saved?.times_per_week ?? sim.times_per_week);
  const [weeks, setWeeks] = useState<Weeks>(sim.saved?.weeks ?? sim.weeks);

  if (sim.status === 'queued')
    return (
      <Page>
        <Card testID="running">
          <ActivityIndicator color={colors.twin} />
          <Txt variant="bodySmall" accessibilityLiveRegion="polite">
            Checking both meals, then running the models…
          </Txt>
        </Card>
      </Page>
    );

  const change = (f: () => void) => {
    f();
    idem.renew();
    save.reset();
  };
  const isSaved = !!sim.saved && sim.saved.times_per_week === times && sim.saved.weeks === weeks;
  const sides = (
    <>
      {sim.a ? <MealSide side="a" meal={sim.a} /> : null}
      {sim.b ? <MealSide side="b" meal={sim.b} /> : null}
    </>
  );
  const notCleared = [sim.a, sim.b].filter((m) => m && m.outcome !== 'checks_passed');

  if (sim.status !== 'done')
    return (
      <Page>
        <Card testID={`state-${sim.status}`}>
          <Txt variant="heading">
            {sim.status === 'blocked' ? 'This meal is blocked' : 'The simulation did not finish'}
          </Txt>
          <Notice tone="warn">{sim.message ?? ''}</Notice>
          <Button kind="secondary" title="Choose other meals" onPress={() => router.back()} />
        </Card>
        {sides}
      </Page>
    );

  return (
    <Page>
      {notCleared.length ? (
        <Notice tone="warn">
          {`${notCleared.map((m) => m!.name).join(' and ')} did not pass every check. The numbers below do not mean it suits you. Open the checks to see why.`}
        </Notice>
      ) : null}
      {sides}
      <Choice
        options={[
          { value: 'day', label: 'Today' },
          { value: 'weeks', label: 'Weeks' },
          { value: 'load', label: 'Blood sugar' },
        ]}
        value={tab}
        onChange={(t) => setTab(t ?? tab)}
      />
      {tab === 'day' ? <DayPanel sim={sim} /> : null}
      {tab === 'weeks' ? (
        <WeightPanel
          sim={sim}
          times={times}
          weeks={weeks}
          onTimes={(n) => change(() => setTimes(n))}
          onWeeks={(n) => change(() => setWeeks(n))}
        />
      ) : null}
      {tab === 'load' ? <LoadPanel sim={sim} /> : null}
      <Card>
        <Button
          testID="save"
          title={isSaved ? 'Saved' : sim.saved ? 'Update the saved comparison' : 'Save this comparison'}
          disabled={isSaved}
          busy={save.isPending}
          onPress={() =>
            save.mutate(
              { id: sim.scenario_id, body: { times_per_week: times, weeks }, key: idem.key },
              { onSuccess: idem.renew },
            )
          }
        />
        <FormError message={save.error?.message} />
        <Button
          testID="reverse"
          kind="quiet"
          title="Compare the other way round"
          onPress={() => router.dismissTo({ pathname: '/lab', params: { a: refText(sim.b), b: refText(sim.a) } })}
        />
        <Txt variant="caption" testID="twin-version">
          Run on version {sim.twin_version} of your twin
          {sim.current_twin_version > sim.twin_version
            ? `. Your twin is now on version ${sim.current_twin_version}; compare again to use it.`
            : ''}
        </Txt>
      </Card>
    </Page>
  );
}
