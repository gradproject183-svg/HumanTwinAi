import { useRouter } from 'expo-router';
import { useState } from 'react';

import { Button, Notice, SavedNote } from '@/components/form';
import type { MealIn } from '@humantwin/api-client';
import { MealForm } from '@/components/meal';
import { Page, Txt } from '@/components/ui';
import { duplicateQuestion } from '@/lib/meals';
import { allergyQuestion } from '@/lib/photo';
import { useAddMeal, useIdempotencyKey } from '@/lib/queries';

export default function AddMealScreen() {
  const router = useRouter();
  const add = useAddMeal();
  const idem = useIdempotencyKey(); // the same key for retries of this form (CI02)
  const [saved, setSaved] = useState<{ id: string; version: number | null } | null>(null);

  const [duplicate, setDuplicate] = useState<{ body: MealIn; message: string } | null>(null);
  const save = async (body: MealIn) => {
    setDuplicate(null);
    const r = await add.mutateAsync({ body, key: idem.key }).catch((e) => {
      const message = duplicateQuestion(e);
      if (message) setDuplicate({ body, message });
      return null;
    });
    if (r) setSaved({ id: r.meal.meal_id, version: r.twin_version });
  };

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

  return (
    <Page intro="Enter what you ate by hand. Nutrients come from USDA FoodData Central; unknown values stay unknown.">
      <MealForm
        submitLabel="Confirm meal"
        busy={add.isPending}
        error={duplicate || allergyQuestion(add.error) ? undefined : add.error?.message}
        question={allergyQuestion(add.error)}
        onSubmit={save}
      />
      {duplicate ? (
        <Notice tone="warn">
          <Txt variant="bodySmall" testID="duplicate">
            {duplicate.message}
          </Txt>
          <Button
            testID="duplicate-yes"
            title="Yes, it is another meal"
            onPress={() => save({ ...duplicate.body, confirm_new: true })}
          />
          <Button title="No, do not save it" kind="quiet" onPress={() => router.back()} />
        </Notice>
      ) : null}
    </Page>
  );
}
