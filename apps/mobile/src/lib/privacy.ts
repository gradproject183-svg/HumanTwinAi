/**
 * The privacy notice (NFR09). Draft wording for the team to review. Facts that depend on the server (where photos are
 * analysed, how long unfinished photos stay, the contact) come from GET /privacy, so the text cannot drift from them.
 * When the app starts storing or sending something new, change this text and NOTICE_DATE in app/account/router.py.
 */
import type { Privacy } from '@humantwin/api-client';

export type PrivacySection = { title: string; lines: string[] };

const PHOTO_ANALYSIS: Record<Privacy['photo_analysis'], (p: Privacy) => string> = {
  off: () => 'Photo analysis is switched off on this server: your photos are stored, but no model looks at them.',
  own_server: () => 'Photos are analysed on the team’s own server. They are not sent to another company.',
  cloud: (p) =>
    `To suggest foods, a smaller copy of your photo is sent to ${p.photo_provider ?? 'an outside company'}, which may process it outside Egypt under its own terms. Your name, email and health records are not sent with it.`,
};

const SENTENCES: Record<Privacy['sentence_reading'], (p: Privacy) => string> = {
  off: () => 'Sentences you type in quick add are read by fixed rules on the team’s server.',
  own_server: () =>
    'Sentences you type in quick add are read on the team’s own server, by fixed rules or a language model. They are not sent to another company.',
  cloud: (p) =>
    `A quick-add sentence that the fixed rules cannot read is sent to ${p.sentence_provider ?? 'an outside company'}, which may process it outside Egypt under its own terms. Only the sentence is sent, so do not write names in it.`,
};

export function privacySections(p: Privacy): PrivacySection[] {
  return [
    {
      title: 'What is stored',
      lines: [
        'Your account: name, email and a protected form of your password. Nobody can read the password itself.',
        'What you enter: date of birth, height, weight, allergies, health conditions, medicines, lab results, goals, food preferences and meals.',
        'Daily records you add: sleep, steps, exercise, weight, stress, energy, symptoms and routines, and your answers to suggestions.',
        'What the app makes from it: the versions of your twin, meal suggestions and the checks behind them.',
        'Technical records: when you signed in or out, and for about a minute your network address, to stop password guessing.',
      ],
    },
    {
      title: 'What it is used for',
      lines: [
        'Only to run the app for you: adding up nutrients, checking meals against your allergies and medicines, and suggesting meals.',
        'There are no ads and nothing is sold. This version does not share your records with other users or with a dietitian.',
      ],
    },
    {
      title: 'Meal photos',
      lines: [
        'Photos are kept in private storage and open only through links that expire after a few minutes.',
        PHOTO_ANALYSIS[p.photo_analysis](p),
        `If you do not confirm a photo meal, its photo is deleted after about ${p.draft_photo_hours} hours.`,
      ],
    },
    {
      title: 'Quick add and phone health data',
      lines: [
        SENTENCES[p.sentence_reading](p),
        'Steps, sleep, exercise and weight are read from your phone’s health app only if you connect it. You can stop it at any time, and the app never writes to it.',
      ],
    },
    {
      title: 'How long it is kept',
      lines: [
        'Until you delete your account.',
        'A meal you correct or delete leaves your totals, but stays in your history until then.',
      ],
    },
    {
      title: 'Deleting your data',
      lines: [
        'Deleting your account removes your records, photos, twin history and suggestions at once. It cannot be undone.',
        'Data in your phone’s own health app is not touched.',
        'What stays is one entry saying that an account was deleted, without your name, email or any ID.',
        'The app makes no backups in this version, so there are no older copies to clear.',
      ],
    },
    {
      title: 'Questions',
      lines: [
        p.contact ? `About your personal data: ${p.contact}` : 'The team has not added a contact address yet.',
        'HumanTwin AI is a student graduation project, not a medical service.',
      ],
    },
  ];
}
