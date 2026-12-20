import { useQueryClient } from '@tanstack/react-query';
import { useRouter } from 'expo-router';
import { useMemo, useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { Button, Choice, Field, FormError, Notice, SavedNote } from '@/components/form';
import { FoodSearch, ItemRow, TotalsSummary } from '@/components/meal';
import { CandidateCard, ModelNote, PhotoPreview } from '@/components/photo';
import { Card, Page, Txt } from '@/components/ui';
import {
  duplicateQuestion,
  guessMealType,
  itemToBody,
  localDate,
  localIso,
  localTime,
  MEAL_TYPES,
  parseLocal,
  validItems,
  type DraftItem,
  type MealType,
} from '@/lib/meals';
import { allergyQuestion, confirmBody, REASON_TITLE, reviewFromCandidates, type ReviewItem } from '@/lib/photo';
import { pickPhoto, preparePhoto, uploadPhoto } from '@/lib/photoUpload';
import {
  abandonPhotoDraft,
  analyzePhoto,
  createPhotoDraft,
  keys,
  useAnalyzerInfo,
  useConfirmPhotoMeal,
  useIdempotencyKey,
  usePhotoDraft,
  usePreview,
} from '@/lib/queries';
import { colors, space } from '@/theme/tokens';

type Busy = null | 'preparing' | 'uploading';

export default function PhotoMealScreen() {
  const router = useRouter();
  const qc = useQueryClient();
  const analyzer = useAnalyzerInfo();
  const createKey = useIdempotencyKey();
  const analyzeKey = useIdempotencyKey();
  const confirmKey = useIdempotencyKey();
  const [draftId, setDraftId] = useState<string | null>(null);
  const [localUri, setLocalUri] = useState<string | null>(null);
  const [busy, setBusy] = useState<Busy>(null);
  const [error, setError] = useState<string | null>(null);
  const draft = usePhotoDraft(draftId);
  const d = draft.data;

  const [review, setReview] = useState<ReviewItem[] | null>(null);
  const [added, setAdded] = useState<DraftItem[]>([]);
  const [manual, setManual] = useState(false);
  const [openedAt] = useState(() => new Date());
  const [mealType, setMealType] = useState<MealType | null>(guessMealType(openedAt.getHours()));
  const [date, setDate] = useState(localDate(openedAt));
  const [time, setTime] = useState(localTime(openedAt));
  const [askAllergy, setAskAllergy] = useState<string | null>(null);
  const [duplicate, setDuplicate] = useState<{ message: string; allergyConfirmed: boolean } | null>(null);
  const [saved, setSaved] = useState<{ id: string; version: number | null } | null>(null);
  const confirm = useConfirmPhotoMeal();

  // the review starts from the candidates once, when the analysis is ready
  const candidates = d?.status === 'ready' ? d.analysis?.candidates : undefined;
  const [reviewFor, setReviewFor] = useState<string | null>(null);
  if (candidates && d?.analysis && reviewFor !== d.analysis.analysis_id) {
    setReviewFor(d.analysis.analysis_id);
    setReview(reviewFromCandidates(candidates));
  }

  const kept = useMemo(
    () => [...(review ?? []).filter((r) => r.accepted && r.draft).map((r) => r.draft!), ...added],
    [review, added],
  );
  const body = useMemo(() => kept.map(itemToBody), [kept]);
  const preview = usePreview(body, validItems(kept));
  const when = parseLocal(date, time);

  // with the model off or no food found, retaking won't help: open manual entry straight away
  const manualFirst =
    d?.status === 'unresolved' && (d.analysis?.reason === 'not_configured' || d.analysis?.reason === 'no_food');
  const showManual = manual || manualFirst;

  async function start(source: 'camera' | 'library') {
    setError(null);
    const picked = await pickPhoto(source);
    if (!picked) return;
    if ('denied' in picked) {
      setError('Camera permission is off. Allow it in Settings, or choose a photo from the library.');
      return;
    }
    try {
      setBusy('preparing');
      const jpeg = await preparePhoto(picked.uri, picked.width, picked.height);
      setLocalUri(jpeg);
      const created = draftId && d?.upload_url ? d : await createPhotoDraft(createKey.key);
      if (!created.upload_url) throw new Error('The upload link has expired. Start again.');
      setBusy('uploading');
      await uploadPhoto(created.upload_url, jpeg);
      setDraftId(created.draft_id);
      const analysed = await analyzePhoto(created.draft_id, analyzeKey.key);
      analyzeKey.renew();
      qc.setQueryData(keys.photo(created.draft_id), analysed);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(null);
    }
  }

  async function save(allergyConfirmed: boolean, confirmNew = false) {
    if (!draftId || !when) return;
    setAskAllergy(null);
    setDuplicate(null);
    const req = {
      ...confirmBody(review ?? [], added, localIso(when), mealType, allergyConfirmed),
      confirm_new: confirmNew,
    };
    const r = await confirm.mutateAsync({ id: draftId, body: req, key: confirmKey.key }).catch((e) => {
      setAskAllergy(allergyQuestion(e));
      const message = duplicateQuestion(e);
      if (message) setDuplicate({ message, allergyConfirmed });
      return null;
    });
    if (r) setSaved({ id: r.meal.meal_id, version: r.twin_version });
  }

  async function discard() {
    if (draftId) await abandonPhotoDraft(draftId).catch(() => null);
    router.back();
  }

  if (saved) {
    return (
      <Page>
        <SavedNote version={saved.version} />
        <Button
          testID="open-meal"
          title="See the meal"
          onPress={() => router.replace({ pathname: '/meals/[id]', params: { id: saved.id } })}
        />
        <Button title="Back to the log" kind="secondary" onPress={() => router.back()} />
      </Page>
    );
  }

  const changeAdded = (next: DraftItem[]) => {
    setAskAllergy(null); // a changed food needs the questions again
    setDuplicate(null);
    setAdded(next);
  };

  // ---- 1. take or choose a photo ----
  if (!draftId || busy) {
    const info = analyzer.data;
    return (
      <Page intro="Photograph your meal from above. The model suggests foods; you check each one before anything is saved.">
        {info && !info.ready ? (
          <Notice tone="warn">
            <Txt variant="bodySmall" testID="analyzer-off">
              {info.analyzer === 'none' ? 'Photo analysis is off on this server.' : info.message} You can still save the
              photo and add the foods by hand.
            </Txt>
          </Notice>
        ) : null}
        <PhotoPreview uri={localUri} />
        {busy ? (
          <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center' }}>
            <ActivityIndicator color={colors.twin} />
            <Txt variant="bodySmall">{busy === 'preparing' ? 'Preparing the photo…' : 'Uploading…'}</Txt>
          </View>
        ) : (
          <>
            <Button testID="take-photo" title="Take a photo" onPress={() => start('camera')} />
            <Button testID="choose-photo" title="Choose a photo" kind="secondary" onPress={() => start('library')} />
            <Button title="Add foods by hand instead" kind="quiet" onPress={() => router.replace('/meals/add')} />
          </>
        )}
        <FormError message={error} />
      </Page>
    );
  }

  if (!d) return <Page intro={draft.error?.message ?? 'Loading…'} />;

  // ---- 2. the model is working ----
  if (d.status === 'analysing') {
    return (
      <Page>
        <PhotoPreview uri={d.photo_url ?? localUri} />
        <View style={{ flexDirection: 'row', gap: space.sm, alignItems: 'center' }} testID="analysing">
          <ActivityIndicator color={colors.twin} />
          <Txt variant="bodySmall">Looking at your photo. This takes up to 30 seconds.</Txt>
        </View>
      </Page>
    );
  }

  const a = d.analysis;
  const unresolved = d.status === 'unresolved';
  return (
    <Page>
      <PhotoPreview uri={d.photo_url ?? localUri} />
      {unresolved && a ? (
        <Notice tone="warn">
          <Txt variant="heading" testID="unresolved-title">
            {REASON_TITLE[a.reason ?? ''] ?? 'No suggestions'}
          </Txt>
          <Txt variant="bodySmall">{a.message}</Txt>
          <Txt variant="bodySmall">{d.manual_entry_note}</Txt>
          {d.upload_url ? (
            <Button testID="retake" title="Take another photo" kind="secondary" onPress={() => start('camera')} />
          ) : null}
          {!showManual ? (
            <Button testID="manual" title="Add the foods by hand" kind="secondary" onPress={() => setManual(true)} />
          ) : null}
        </Notice>
      ) : null}

      {a && a.status === 'done' ? (
        <Card>
          <Txt variant="heading">Suggested foods</Txt>
          {a.dish ? (
            <Txt variant="bodySmall" testID="predicted-dish">
              Looks like: {a.dish} (predicted)
            </Txt>
          ) : null}
          <ModelNote analysis={a} />
          {a.allergy ? (
            <Notice tone={a.allergy.status === 'no_allergies' ? 'info' : 'warn'}>
              <Txt variant="bodySmall" testID="allergy-note">
                {a.allergy.message}
              </Txt>
            </Notice>
          ) : null}
          {(review ?? []).map((item, i) => (
            <CandidateCard
              key={item.candidateIndex}
              item={item}
              onChange={(next) => {
                setAskAllergy(null); // a changed food needs the question again
                setDuplicate(null);
                setReview((review ?? []).map((x, j) => (j === i ? next : x)));
              }}
            />
          ))}
        </Card>
      ) : null}

      {!unresolved || showManual ? (
        <Card>
          <Txt variant="heading">{unresolved ? 'Foods in this meal' : 'Anything the model missed?'}</Txt>
          {added.map((item, i) => (
            <ItemRow
              key={`${item.food_id}-${i}`}
              item={item}
              index={100 + i}
              onChange={(next) => changeAdded(added.map((x, j) => (j === i ? next : x)))}
              onRemove={() => changeAdded(added.filter((_, j) => j !== i))}
            />
          ))}
          <FoodSearch
            onPick={(h) => changeAdded([...added, { food_id: h.food_id, name: h.name, fdc_id: h.fdc_id, grams: 100 }])}
          />
        </Card>
      ) : null}

      {kept.length ? (
        <>
          <Choice label="Meal" options={MEAL_TYPES} value={mealType} onChange={setMealType} clearable />
          <View style={{ flexDirection: 'row', gap: space.sm }}>
            <View style={{ flex: 3 }}>
              <Field label="Date" value={date} onChangeText={setDate} placeholder="YYYY-MM-DD" />
            </View>
            <View style={{ flex: 2 }}>
              <Field label="Time" value={time} onChangeText={setTime} placeholder="HH:MM" />
            </View>
          </View>
          <Card testID="photo-preview-totals">
            <Txt variant="heading">Nutrients</Txt>
            <Txt variant="caption">From FoodData Central for the foods and grams above. Not saved yet.</Txt>
            {preview.data ? <TotalsSummary totals={preview.data.totals} testID="photo-totals" /> : null}
          </Card>
        </>
      ) : null}

      {askAllergy ? (
        <Notice tone="warn">
          <Txt variant="bodySmall" testID="allergy-confirm">
            {askAllergy}
          </Txt>
          <Button testID="allergy-yes" title="Yes, I checked. Save the meal" onPress={() => save(true)} />
          <Button title="Let me check the foods" kind="quiet" onPress={() => setAskAllergy(null)} />
        </Notice>
      ) : duplicate ? (
        <Notice tone="warn">
          <Txt variant="bodySmall" testID="duplicate">
            {duplicate.message}
          </Txt>
          <Button
            testID="duplicate-yes"
            title="Yes, it is another meal"
            onPress={() => save(duplicate.allergyConfirmed, true)}
          />
          <Button title="Let me check the foods" kind="quiet" onPress={() => setDuplicate(null)} />
        </Notice>
      ) : (
        <Button
          testID="confirm-photo-meal"
          title="Confirm meal"
          busy={confirm.isPending}
          disabled={!kept.length || !validItems(kept) || !when}
          onPress={() => save(false)}
        />
      )}
      <FormError
        message={
          askAllergy || duplicate || allergyQuestion(confirm.error) || duplicateQuestion(confirm.error)
            ? undefined
            : confirm.error?.message
        }
      />
      <Button title="Discard this photo" kind="quiet" onPress={discard} />
    </Page>
  );
}
