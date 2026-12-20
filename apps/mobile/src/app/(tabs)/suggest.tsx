import { useFocusEffect, useRouter } from 'expo-router';
import { useCallback, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { Button, Choice, FormError, Notice, Pill } from '@/components/form';
import { FeedbackPanel } from '@/components/feedback';
import { CheckChips, Considered, RecommendationCard } from '@/components/recommendation';
import { Card, Screen, Txt } from '@/components/ui';
import type { ApiFailure } from '@/lib/api';
import { MEAL_TYPES, guessMealType, localDate, localIso, mealTypeLabel, type MealType } from '@/lib/meals';
import { useAnotherOption, useAskRecommendation, useIdempotencyKey, useLatestRecommendation } from '@/lib/queries';
import { FIX, STATE_TITLE, isWorking } from '@/lib/recommend';
import { colors, space } from '@/theme/tokens';

export default function SuggestScreen() {
  const router = useRouter();
  const latest = useLatestRecommendation();
  const ask = useAskRecommendation();
  const other = useAnotherOption();
  const askKey = useIdempotencyKey();
  const otherKey = useIdempotencyKey();
  const [mealType, setMealType] = useState<MealType>(() => guessMealType(new Date().getHours()));

  const { refetch } = latest;
  // a change made on another tab (a new allergy, a logged meal) may have made the suggestion outdated
  useFocusEffect(
    useCallback(() => {
      void refetch();
    }, [refetch]),
  );

  const rec = latest.data;
  const working = ask.isPending || other.isPending || isWorking(rec);
  const error = (ask.error ?? other.error) as ApiFailure | null;

  const chooseType = (t: MealType | null) => {
    if (!t) return;
    setMealType(t);
    askKey.renew(); // a different question is a different request
  };
  const start = () => {
    other.reset();
    ask.mutate(
      { body: { meal_type: mealType, local_time: localIso(new Date()) }, key: askKey.key },
      { onSuccess: askKey.renew },
    );
  };
  const another = (id: string) => {
    ask.reset();
    other.mutate({ id, localTime: localIso(new Date()), key: otherKey.key }, { onSuccess: otherKey.renew });
  };

  return (
    <Screen title="What should I eat?" subtitle="A catalogue meal, shown only when it passes every check.">
      <Card>
        <Choice label="For" options={MEAL_TYPES} value={mealType} onChange={chooseType} />
        <Button testID="ask" title={rec ? 'Ask again' : 'Suggest a meal'} onPress={start} busy={working} />
        <FormError message={error?.message} />
        {error?.code === 'profile_needed' ? (
          <Button kind="secondary" title={FIX.about.label} onPress={() => router.push(FIX.about.href)} />
        ) : null}
      </Card>

      {latest.isLoading ? <ActivityIndicator color={colors.twin} /> : null}
      {latest.isError && !rec ? (
        <Card>
          <FormError message="Your last suggestion could not be loaded." />
          <Button kind="secondary" title="Try again" onPress={() => void refetch()} />
        </Card>
      ) : null}

      {working ? (
        <Card testID="working">
          <ActivityIndicator color={colors.twin} />
          <Txt variant="bodySmall" accessibilityLiveRegion="polite">
            Checking catalogue meals against your allergies, medicines and today’s meals…
          </Txt>
        </Card>
      ) : rec ? (
        <>
          <View style={{ flexDirection: 'row', gap: space.sm, flexWrap: 'wrap' }}>
            <Pill
              text={`${mealTypeLabel(rec.meal_type)} · ${
                rec.local_date === localDate(new Date()) ? 'today' : rec.local_date
              }`}
            />
          </View>
          {rec.status === 'OUTDATED' ? (
            <Card testID="state-OUTDATED">
              <Txt variant="heading">{STATE_TITLE.OUTDATED}</Txt>
              <Notice tone="warn">{rec.outdated_reason ?? ''}</Notice>
              <Txt variant="caption">It stays below as it was. Check again before you use it.</Txt>
              <Button testID="check-again" title="Check again" onPress={start} />
            </Card>
          ) : null}
          {rec.meal ? (
            <RecommendationCard
              rec={rec}
              actions={
                <View style={{ gap: space.md }}>
                  {rec.status === 'RELEASED' ? (
                    <Button
                      testID="simulate-recommendation"
                      title="Simulate"
                      kind="secondary"
                      onPress={() =>
                        router.push({
                          pathname: '/lab',
                          params: {
                            entryType: 'recommendation',
                            entryId: rec.recommendation_id,
                            entryToken: String(Date.now()),
                          },
                        })
                      }
                    />
                  ) : null}
                  {rec.status === 'RELEASED' ? (
                    <Button
                      testID="another"
                      kind="secondary"
                      title="Show another option"
                      onPress={() => another(rec.recommendation_id)}
                    />
                  ) : null}
                  <FeedbackPanel key={rec.recommendation_id} rec={rec} />
                </View>
              }
            />
          ) : rec.status === 'WITHHELD' || rec.status === 'NEEDS_INFORMATION' || rec.status === 'INCOMPLETE' ? (
            <Card testID={`state-${rec.status}`}>
              <Txt variant="heading">{STATE_TITLE[rec.status]}</Txt>
              <Notice tone="warn">{rec.message ?? ''}</Notice>
              {rec.fix ? (
                <Button testID="fix" title={FIX[rec.fix].label} onPress={() => router.push(FIX[rec.fix!].href)} />
              ) : null}
              {rec.status === 'INCOMPLETE' ? <Button testID="retry" title="Try again" onPress={start} /> : null}
              {rec.checks.length ? (
                <>
                  {rec.checked_meal ? <Txt variant="caption">Checks on “{rec.checked_meal}”</Txt> : null}
                  <CheckChips checks={rec.checks} />
                </>
              ) : null}
              <Considered rec={rec} />
            </Card>
          ) : null}
        </>
      ) : null}
    </Screen>
  );
}
