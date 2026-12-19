import { Link, useRouter } from 'expo-router';
import { Pressable } from 'react-native';

import { ApiStatusCard } from '@/components/ApiStatusCard';
import { Button, Pill } from '@/components/form';
import { TotalsSummary } from '@/components/meal';
import { QuickAdd, RecordRow } from '@/components/records';
import { Card, Screen, Txt } from '@/components/ui';
import { useHealth } from '@/lib/api';
import { useAuth } from '@/lib/auth';
import { localDate } from '@/lib/meals';
import { useDailyRecords, useNutritionDays, useProfile } from '@/lib/queries';
import { colors, minTouch } from '@/theme/tokens';

function TwinCard() {
  const router = useRouter();
  const profile = useProfile();
  const p = profile.data;
  if (!p) return null;
  if (p.twin.current_version === 0) {
    return (
      <Card testID="twin-setup">
        <Txt variant="heading">Set up your twin</Txt>
        <Txt variant="bodySmall">
          A few questions about you, your allergies and your goal. You can skip any of them.
        </Txt>
        <Button title="Start" onPress={() => router.push('/onboarding')} />
      </Card>
    );
  }
  const unknown = p.unknown.length;
  return (
    <Card testID="twin-card">
      <Txt variant="heading">Your twin</Txt>
      <Pill text={`Version ${p.twin.current_version}`} tone="ok" />
      {p.twin.updated_at ? <Txt variant="caption">Updated {new Date(p.twin.updated_at).toLocaleString()}</Txt> : null}
      {unknown ? (
        <Txt variant="bodySmall">
          Still unknown: {p.unknown.map((u) => u.replace(/_/g, ' ').replace(' cm', '').replace(' kg', '')).join(', ')}.
        </Txt>
      ) : (
        <Txt variant="bodySmall">All profile questions answered.</Txt>
      )}
      <Link href="/twin/history" asChild>
        <Pressable accessibilityRole="link" style={{ minHeight: minTouch, justifyContent: 'center' }}>
          <Txt variant="body" style={{ color: colors.twin }}>
            Twin history →
          </Txt>
        </Pressable>
      </Link>
    </Card>
  );
}

function TodayTotals() {
  const router = useRouter();
  const today = localDate(new Date());
  const days = useNutritionDays(today, today);
  const day = days.data?.days[0];
  return (
    <Card testID="today-totals">
      <Txt variant="heading">Eaten today</Txt>
      {days.isLoading ? <Txt variant="bodySmall">Loading…</Txt> : null}
      {days.data && !day ? <Txt variant="bodySmall">No meals entered today.</Txt> : null}
      {day ? (
        <>
          <Txt variant="caption">
            {day.meals} {day.meals === 1 ? 'meal' : 'meals'}
          </Txt>
          <TotalsSummary totals={day.totals} testID="today" />
        </>
      ) : null}
      <Button title="Add a meal" kind="secondary" onPress={() => router.push('/meals/add')} />
    </Card>
  );
}

function TodayRecords() {
  const router = useRouter();
  const today = localDate(new Date());
  const records = useDailyRecords(today, today);
  return (
    <Card testID="today-records">
      <Txt variant="heading">Today’s records</Txt>
      {records.error ? <Txt variant="bodySmall">{records.error.message}</Txt> : null}
      {records.data?.length === 0 ? <Txt variant="bodySmall">No sleep, activity or weight recorded today.</Txt> : null}
      {records.data?.map((r) => (
        <RecordRow
          key={r.record_id}
          record={r}
          onPress={() => router.push({ pathname: '/records/[id]', params: { id: r.record_id } })}
        />
      ))}
      <Button
        testID="open-progress"
        title="See your progress"
        kind="secondary"
        onPress={() => router.push('/progress')}
      />
    </Card>
  );
}

function AssistantCard() {
  const router = useRouter();
  return (
    <Card testID="assistant-card">
      <Txt variant="heading">Ask your assistant</Txt>
      <Txt variant="bodySmall">
        “Can I eat tahini?” · “What did I eat today?” It checks your record and saves nothing on its own.
      </Txt>
      <Button testID="open-assistant" title="Open the assistant" onPress={() => router.push('/assistant')} />
    </Card>
  );
}

export default function TodayScreen() {
  const health = useHealth();
  const { user } = useAuth();
  return (
    <Screen
      title={user ? `Hello, ${user.name.split(' ')[0]}` : 'Today'}
      subtitle="Your twin, today's totals and your next meal.">
      <TwinCard />
      <AssistantCard />
      <QuickAdd />
      <TodayTotals />
      <TodayRecords />
      <ApiStatusCard
        health={health.data}
        isLoading={health.isLoading}
        isError={health.isError}
        onRetry={() => health.refetch()}
      />
      <Link href="/connection" asChild>
        <Pressable accessibilityRole="link" style={{ minHeight: minTouch, justifyContent: 'center' }}>
          <Txt variant="body" style={{ color: colors.twin }}>
            See service details →
          </Txt>
        </Pressable>
      </Link>
    </Screen>
  );
}
