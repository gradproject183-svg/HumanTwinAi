/** The assistant (INC-07B): sending a message and where its buttons lead. The server decides every answer. */
import type { AssistantMeal, AssistantReply } from '@humantwin/api-client';
import type { Href } from 'expo-router';

import { api, unwrap } from './api';
import { localIso, type DraftItem } from './meals';
import { CHECK_LABEL, RESULT_LABEL } from './recommend';

/** One message, one answer. Saves nothing. */
export async function sendMessage(text: string) {
  return unwrap(await api.POST('/api/v1/assistant/messages', { body: { text, local_time: localIso(new Date()) } }));
}

export const START_GRAMS = 100;

export const QUICK_ACTIONS = ['What should I eat?', 'Can I eat tahini?', 'What did I eat today?', 'أكلت إيه النهارده؟'];

const SCREENS: Record<string, { href: Href; tab?: boolean }> = {
  allergies: { href: '/profile/allergies' },
  medications: { href: '/medications' },
  about: { href: '/profile/about' },
  preferences: { href: '/profile/preferences' },
  suggest: { href: '/suggest', tab: true },
  log: { href: '/log', tab: true },
  add_meal: { href: '/meals/add' },
  add_record: { href: '/records/add' },
};

/** The screen of an `open_screen` action, or null for one this version of the app does not know. */
export function screenOf(target: string | null): { href: Href; tab?: boolean } | null {
  return (target && SCREENS[target]) || null;
}

/** "Allergies: Failed (R1)"; the food is named when the answer is about more than one. */
export function checkLine(c: AssistantReply['checks'][number], several: boolean): string {
  const line = `${CHECK_LABEL[c.check_type]}: ${RESULT_LABEL[c.result]}${c.rule ? ` (${c.rule})` : ''}`;
  return several && c.food ? `${c.food} · ${line}` : line;
}

export type Choice = AssistantMeal['items'][number]['options'][number] | 'leave_out' | null;

/** What each food of a proposed meal starts as: filled in only when the words name exactly one food. */
export function startChoices(meal: AssistantMeal): Choice[] {
  return meal.items.map((i) => i.food ?? null);
}

/** The foods to put in the meal form once every question is answered, or null while one is open. */
export function chosenItems(meal: AssistantMeal, choices: Choice[]): DraftItem[] | null {
  if (choices.some((c) => c === null)) return null;
  return meal.items.flatMap((item, i) => {
    const c = choices[i];
    if (!c || c === 'leave_out') return [];
    return [{ food_id: c.food_id, name: c.name, fdc_id: c.fdc_id, grams: item.grams ?? START_GRAMS }];
  });
}
