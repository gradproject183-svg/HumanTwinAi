/** The assistant's chat pieces (INC-07B): bubbles, the checks and sources behind an answer, and Save cards. */
import type { AssistantMeal, AssistantReply, DailyRecordIn, MealIn } from '@humantwin/api-client';
import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { Button, FormError, Notice, Pill, SavedNote } from '@/components/form';
import { MealForm, SourceLink } from '@/components/meal';
import { useExerciseLabel } from '@/components/records';
import { Card, Txt } from '@/components/ui';
import { START_GRAMS, checkLine, chosenItems, screenOf, startChoices, type Choice } from '@/lib/assistant';
import { duplicateQuestion, localIso, shortName, type MealType } from '@/lib/meals';
import { useAddMeal, useAddRecords, useAskRecommendation, useIdempotencyKey } from '@/lib/queries';
import { resultTone } from '@/lib/recommend';
import { describeProposal } from '@/lib/records';
import { colors, minTouch, radius, space } from '@/theme/tokens';

const isArabic = (text: string) => /[\u0600-\u06FF]/.test(text);

export function Bubble({ from, text, testID }: { from: 'user' | 'assistant'; text: string; testID?: string }) {
  const mine = from === 'user';
  return (
    <View style={[styles.bubble, mine ? styles.mine : styles.theirs]}>
      <Txt
        variant="body"
        testID={testID}
        accessibilityLiveRegion={mine ? undefined : 'polite'}
        style={[mine ? styles.mineText : undefined, isArabic(text) ? styles.rtl : undefined]}>
        {text}
      </Txt>
    </View>
  );
}

export function Chips({
  items,
  onPick,
  disabled,
}: {
  items: string[];
  onPick: (t: string) => void;
  disabled: boolean;
}) {
  return (
    <View style={styles.row}>
      {items.map((t) => (
        <Pressable
          key={t}
          accessibilityRole="button"
          accessibilityState={{ disabled }}
          onPress={disabled ? undefined : () => onPick(t)}
          style={styles.chip}>
          <Txt variant="bodySmall" style={styles.chipText}>
            {t}
          </Txt>
        </Pressable>
      ))}
    </View>
  );
}

/** Records the assistant understood. Nothing is saved before Save. */
export function RecordsCard({ records }: { records: DailyRecordIn[] }) {
  const save = useAddRecords();
  const idem = useIdempotencyKey(); // one key for this card: a second tap never saves twice
  const label = useExerciseLabel();
  const [state, setState] = useState<'open' | 'dropped' | { version: number | null }>('open');
  if (state === 'dropped') return <Txt variant="caption">Not saved.</Txt>;
  if (state !== 'open') return <SavedNote version={state.version} />;
  return (
    <Card testID="records-card">
      {records.map((r, i) => (
        <Txt key={i} variant="body" testID={`proposal-${i}`}>
          {describeProposal(r, label)}
        </Txt>
      ))}
      <FormError message={save.error?.message} />
      <Button
        testID="save-records"
        title="Save"
        busy={save.isPending}
        onPress={async () => {
          const r = await save.mutateAsync({ records, key: idem.key }).catch(() => null);
          if (r) setState({ version: r.twin_version });
        }}
      />
      <Button title="Not what I meant" kind="quiet" onPress={() => setState('dropped')} />
    </Card>
  );
}

/** Foods the assistant found: first which food each word means, then the ordinary meal form with Save. */
export function MealProposal({ meal }: { meal: AssistantMeal }) {
  const add = useAddMeal();
  const idem = useIdempotencyKey();
  const [choices, setChoices] = useState<Choice[]>(() => startChoices(meal));
  const [opened] = useState(() => new Date());
  const [duplicate, setDuplicate] = useState<{ body: MealIn; message: string } | null>(null);
  const [state, setState] = useState<'open' | 'dropped' | { version: number | null }>('open');
  const items = useMemo(() => chosenItems(meal, choices), [meal, choices]);
  const initial = useMemo(
    () => ({ meal_type: (meal.meal_type ?? null) as MealType | null, when: opened, items: items ?? [] }),
    [meal, opened, items],
  );
  const save = async (body: MealIn) => {
    setDuplicate(null);
    const r = await add.mutateAsync({ body, key: idem.key }).catch((e) => {
      const message = duplicateQuestion(e);
      if (message) {
        setDuplicate({ body, message });
        idem.renew(); // the answer to the question is a new request
      }
      return null;
    });
    if (r) setState({ version: r.twin_version });
  };

  if (state === 'dropped') return <Txt variant="caption">Not saved.</Txt>;
  if (state !== 'open') return <SavedNote version={state.version} />;
  const open = choices.findIndex((c) => c === null);
  if (open >= 0) {
    const item = meal.items[open];
    const choose = (c: Choice) => setChoices(choices.map((x, i) => (i === open ? c : x)));
    return (
      <Card testID="which-food">
        <Txt variant="heading">Which “{item.said}”?</Txt>
        {item.options.map((o) => (
          <Button key={o.food_id} title={o.name} kind="secondary" onPress={() => choose(o)} />
        ))}
        <Button
          testID="leave-out"
          title="None of these, leave it out"
          kind="quiet"
          onPress={() => choose('leave_out')}
        />
      </Card>
    );
  }
  const unset = meal.items.filter((i, n) => i.grams === null && choices[n] !== 'leave_out');
  return (
    <View testID="meal-card" style={{ gap: space.sm }}>
      {unset.length ? (
        <Notice>
          {`You did not say how much: ${unset.map((i) => i.said).join(', ')}. ${START_GRAMS} g is only where the form starts. Set what you ate.`}
        </Notice>
      ) : null}
      <MealForm
        initial={initial}
        submitLabel="Save this meal"
        busy={add.isPending}
        error={duplicate ? undefined : add.error?.message}
        onSubmit={(body) => void save(body)}
      />
      {duplicate ? (
        <Notice tone="warn">
          <Txt variant="bodySmall">{duplicate.message}</Txt>
          <Button
            testID="duplicate-yes"
            title="Yes, it is another meal"
            onPress={() => void save({ ...duplicate.body, confirm_new: true })}
          />
        </Notice>
      ) : null}
      <Button title="Do not save it" kind="quiet" onPress={() => setState('dropped')} />
    </View>
  );
}

/** One button of an answer. Asking for a meal sends the ordinary request once, then opens Suggest. */
function ActionButton({ action }: { action: AssistantReply['actions'][number] }) {
  const router = useRouter();
  const ask = useAskRecommendation();
  const idem = useIdempotencyKey();
  if (action.type === 'ask_recommendation') {
    const start = async () => {
      const body = { meal_type: action.target as MealType | null, local_time: localIso(new Date()) };
      const r = await ask.mutateAsync({ body, key: idem.key }).catch(() => null);
      if (!r) return;
      idem.renew();
      router.dismissTo('/suggest');
    };
    return (
      <>
        <Button testID="ask-meal" title={action.label} busy={ask.isPending} onPress={() => void start()} />
        <FormError message={ask.error?.message} />
      </>
    );
  }
  const screen = screenOf(action.target);
  if (!screen) return null;
  return (
    <Button
      testID={`open-${action.target}`}
      title={action.label}
      kind="secondary"
      onPress={() => (screen.tab ? router.dismissTo(screen.href) : router.push(screen.href))}
    />
  );
}

const SHOWN_SOURCES = 4;

export function AssistantMessage({
  reply,
  last,
  busy,
  onSuggestion,
}: {
  reply: AssistantReply;
  last: boolean;
  busy: boolean;
  onSuggestion: (text: string) => void;
}) {
  const [all, setAll] = useState(false);
  const several = new Set(reply.checks.map((c) => c.food)).size > 1;
  const sources = all ? reply.sources : reply.sources.slice(0, SHOWN_SOURCES);
  return (
    <View style={styles.message}>
      <Bubble from="assistant" text={reply.reply} testID="reply" />
      {reply.used_llm ? <Pill text="General information" /> : null}
      {reply.checks.length ? (
        <View style={styles.row}>
          {reply.checks.map((c, i) => (
            <Pill key={i} text={checkLine(c, several)} tone={resultTone(c.result)} />
          ))}
        </View>
      ) : null}
      {sources.length ? (
        <View testID="sources">
          {sources.map((s, i) => {
            const before = sources.slice(0, i).filter((x) => x.name === s.name).length; // two pages of one source
            const label = before ? `${shortName(s.name)} (${before + 1})` : shortName(s.name);
            return <SourceLink key={s.url} url={s.url} label={label} />;
          })}
          {reply.sources.length > sources.length ? (
            <Button title={`Show all ${reply.sources.length} sources`} kind="quiet" onPress={() => setAll(true)} />
          ) : null}
        </View>
      ) : null}
      {reply.proposals.length ? <RecordsCard records={reply.proposals as DailyRecordIn[]} /> : null}
      {reply.meal ? <MealProposal meal={reply.meal} /> : null}
      {reply.actions.map((a) => (
        <ActionButton key={`${a.type}-${a.target}`} action={a} />
      ))}
      {last && reply.suggestions.length ? (
        <Chips items={reply.suggestions} onPick={onSuggestion} disabled={busy} />
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  message: { gap: space.sm, alignItems: 'stretch' },
  bubble: { borderRadius: radius.card, paddingHorizontal: space.md, paddingVertical: space.sm, maxWidth: '92%' },
  mine: { alignSelf: 'flex-end', backgroundColor: colors.ink },
  mineText: { color: colors.surface },
  theirs: { alignSelf: 'flex-start', backgroundColor: colors.surface, borderWidth: 1, borderColor: colors.border },
  rtl: { writingDirection: 'rtl', textAlign: 'right' },
  row: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    minHeight: minTouch,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    borderRadius: radius.chip,
    borderWidth: 1,
    borderColor: colors.twin,
    backgroundColor: colors.surface,
  },
  chipText: { color: colors.twin },
});
