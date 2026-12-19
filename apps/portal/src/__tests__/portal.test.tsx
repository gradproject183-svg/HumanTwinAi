/** The portal against a fake server at the network level, so the session, retry and screens are the real ones. */
import type { PortalSession, SharedRecommendation } from '@humantwin/api-client';
import { cleanup, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { App } from '../App';
import { api, setSession } from '../session';

type Call = { method: string; path: string; auth: string | null; key: string | null; body: unknown };
type Answer = [status: number, body?: unknown];
let calls: Call[] = [];
let routes: Record<string, (c: Call) => Answer> = {};

const session = (n = 1): PortalSession => ({
  access_token: `token-${n}`,
  expires_in: 900,
  name: 'Dr. Salma',
  license_number: 'L-1',
});
const patient = {
  user_id: 'u1',
  name: 'Mona',
  scopes: ['profile', 'recommendations'],
  granted_at: '2026-12-01T10:00:00Z',
};
const checks = ['foods_known', 'allergies', 'medicines', 'clinical_limits', 'twin_version'].map((check_type) => ({
  check_type,
  result: 'PASSED',
  text: `${check_type} text`,
  rule: check_type === 'allergies' ? 'R1' : null,
  rule_text: 'rule words',
  sources: [{ name: 'A source', url: 'https://example.org/s' }],
  queries_run: 1,
}));
const totals = {
  complete: false,
  nutrients: [
    { key: 'energy_kcal', label: 'Energy', unit: 'kcal', value: 480, complete: true, missing_from: [] },
    { key: 'protein', label: 'Protein', unit: 'g', value: 12, complete: false, missing_from: ['Lentils'] },
    { key: 'sodium', label: 'Sodium', unit: 'mg', value: null, complete: false, missing_from: ['Lentils'] },
  ],
};
const suggestion = (over: object = {}) =>
  ({
    patient_id: 'u1',
    patient_name: 'Mona',
    can_review: true,
    review: null,
    recommendation: {
      recommendation_id: 'r1',
      status: 'RELEASED',
      created_at: '2026-12-19T10:00:00Z',
      meal_type: 'lunch',
      twin_version: 7,
      outdated_reason: null,
      meal: {
        name: 'Koshari',
        items: [{ food_id: 'f1', name: 'Lentils', grams: 100, fdc_id: '1', food_name: 'Lentils' }],
        totals,
      },
      checks,
      reasons: [],
      limitations: [],
    },
    ...over,
  }) as unknown as SharedRecommendation;

const D = '/api/v1/dietitian';

beforeEach(() => {
  calls = [];
  window.location.hash = '';
  routes = {
    [`POST ${D}/refresh`]: () => [200, session()],
    [`GET ${D}/patients`]: () => [200, [patient]],
    [`GET ${D}/reviews/queue`]: () => [200, [suggestion()]],
    [`GET ${D}/recommendations/r1`]: () => [200, suggestion()],
    [`GET ${D}/foods`]: () => [
      200,
      [
        { food_id: 'f1', name: 'Lentils', food_name: 'Lentils' },
        { food_id: 'f2', name: 'Tahini', food_name: 'Sesame butter' },
      ],
    ],
    [`GET ${D}/share-code`]: () => [200, { share_code: 'ABCD-2345' }],
  };
  vi.stubGlobal('fetch', async (input: RequestInfo | URL, init?: RequestInit) => {
    const r = new Request(input, init);
    const text = await r.text();
    const call: Call = {
      method: r.method,
      path: new URL(r.url).pathname,
      auth: r.headers.get('Authorization'),
      key: r.headers.get('Idempotency-Key'),
      body: text ? JSON.parse(text) : null,
    };
    calls.push(call);
    const [status, body] = routes[`${call.method} ${call.path}`]?.(call) ?? [404, { message: 'no route' }];
    return new Response(status === 204 ? null : JSON.stringify(body), {
      status,
      headers: { 'Content-Type': 'application/json' },
    });
  });
});
afterEach(() => {
  cleanup();
  setSession(null);
  vi.unstubAllGlobals();
});

const start = async (hash = '') => {
  window.location.hash = hash;
  render(<App />);
  return userEvent.setup();
};
const sent = (path: string) => calls.filter((c) => c.path.endsWith(path));

describe('Session', () => {
  it('signs in, and keeps no token in browser storage', async () => {
    routes[`POST ${D}/refresh`] = () => [401, { message: 'Sign in again to continue.' }];
    routes[`POST ${D}/login`] = (c) =>
      (c.body as { password: string }).password === 'right password'
        ? [200, session()]
        : [401, { code: 'unauthorized', message: 'Wrong email or password.' }];
    const user = await start();
    await user.type(await screen.findByLabelText('Email'), 'salma@example.com');
    await user.type(screen.getByLabelText('Password'), 'wrong');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect((await screen.findByRole('alert')).textContent).toBe('Wrong email or password.');
    await user.clear(screen.getByLabelText('Password'));
    await user.type(screen.getByLabelText('Password'), 'right password');
    await user.click(screen.getByRole('button', { name: 'Sign in' }));
    expect(await screen.findByRole('heading', { name: 'Patients' })).toBeTruthy();
    expect(localStorage.length + sessionStorage.length).toBe(0);
  });

  it('tells a new dietitian that the licence is not verified', async () => {
    routes[`POST ${D}/refresh`] = () => [401, { message: 'x' }];
    const user = await start();
    await user.click(await screen.findByRole('button', { name: 'Create a dietitian account' }));
    expect(screen.getByLabelText('Licence number')).toBeTruthy();
    expect(screen.getByText(/does not verify the licence/)).toBeTruthy();
  });

  it('refreshes once for several requests at the same time, then repeats them', async () => {
    setSession(session(1));
    const needsTwo = (c: Call): Answer => (c.auth === 'Bearer token-2' ? [200, []] : [401, { message: 'expired' }]);
    routes[`GET ${D}/patients`] = needsTwo;
    routes[`GET ${D}/reviews/queue`] = needsTwo;
    routes[`POST ${D}/refresh`] = () => [200, session(2)];
    const answers = await Promise.all([
      api.GET('/api/v1/dietitian/patients'),
      api.GET('/api/v1/dietitian/reviews/queue'),
      api.GET('/api/v1/dietitian/patients'),
    ]);
    expect(answers.map((a) => a.response.status)).toEqual([200, 200, 200]);
    expect(sent('/refresh')).toHaveLength(1);
  });

  it('signs out', async () => {
    routes[`POST ${D}/logout`] = () => [204];
    const user = await start();
    await user.click(await screen.findByRole('button', { name: 'Sign out' }));
    expect(await screen.findByRole('heading', { name: 'Dietitian portal' })).toBeTruthy();
  });
});

describe('Records', () => {
  const profile = {
    date_of_birth: null,
    sex: 'female',
    height_cm: 165,
    weight_kg: null,
    allergies_declared: 'unknown',
    allergies: [],
    conditions_declared: 'none',
    conditions: [],
    dietary_rules: [],
    likes: [],
    dislikes: [],
    goals: [],
    labs: [],
    unknown: [],
  };

  it('offers only the shared parts, and keeps unknown apart from none', async () => {
    routes[`GET ${D}/patients/u1/records`] = () => [200, { scope: 'profile', since: null, profile }];
    const user = await start();
    await user.click(await screen.findByRole('link', { name: 'Open records' }));
    expect((await screen.findAllByRole('tab')).map((t) => t.textContent)).toEqual(['Profile', 'Suggestions']);
    expect(screen.getByText(/Not shared with you: Meals, Daily records, Medicines/)).toBeTruthy();
    expect(await screen.findByText('Unknown: not answered yet')).toBeTruthy();
    expect(screen.getByText('None, as the person said')).toBeTruthy();
  });

  it('shows nothing when sharing has just ended', async () => {
    routes[`GET ${D}/patients/u1/records`] = () => [403, { code: 'not_shared', message: 'This is not shared.' }];
    await start('#/patients/u1');
    expect((await screen.findByRole('alert')).textContent).toContain('This is not shared.');
    expect(screen.queryByText('Date of birth')).toBeNull();
  });
});

describe('Review', () => {
  it('says the review is optional, and lists missing amounts as unknown', async () => {
    await start('#/queue');
    expect(await screen.findByText('Koshari')).toBeTruthy();
    expect(screen.getByText(/Your review is optional/)).toBeTruthy();
    expect(screen.getByText(/Protein at least 12 g · Sodium unknown/)).toBeTruthy();
  });

  it('shows the five checks of the original and needs a decision and a reason', async () => {
    routes['POST /api/v1/recommendations/r1/review'] = () => [201, {}];
    const user = await start('#/review/r1');
    const original = await screen.findByRole('region', { name: 'Original suggestion' });
    expect(within(original).getAllByText('Passed')).toHaveLength(5);
    expect(within(original).getByText('Rule R1: rule words')).toBeTruthy();
    const save = () => screen.getByRole('button', { name: 'Save review' }) as HTMLButtonElement;
    expect(save().disabled).toBe(true);
    await user.click(screen.getByLabelText('Approve it as it is'));
    expect(save().disabled).toBe(true);
    await user.type(screen.getByLabelText('Reason, shown to the person'), 'Good portion.');
    await user.click(save());
    await waitFor(() => expect(sent('/review')).toHaveLength(1));
    expect(sent('/review')[0].body).toEqual({ decision: 'approve', reason: 'Good portion.' });
    expect(sent('/review')[0].key).toMatch(/^[0-9a-f]{32}$/);
  });

  it('sends a change, then shows the check that stopped it and lets the dietitian correct it', async () => {
    let saved = false;
    const review = {
      review_id: 'v1',
      recommendation_id: 'r1',
      decision: 'revise',
      reason: 'More fat.',
      reviewed_at: '2026-12-19T11:00:00Z',
      reviewer_name: 'Dr. Salma',
      reviewer_license: 'L-1',
      earlier_attempts: 0,
      revision: {
        status: 'WITHHELD',
        message: null,
        note: null,
        outdated_reason: null,
        twin_version: 7,
        meal: null,
        checks: [{ ...checks[1], result: 'FAILED', text: 'An allergy rule stopped this.' }],
      },
    };
    routes[`GET ${D}/recommendations/r1`] = () => [200, suggestion(saved ? { review } : {})];
    routes['POST /api/v1/recommendations/r1/review'] = () => {
      saved = true;
      return [201, {}];
    };
    const user = await start('#/review/r1');
    await user.click(await screen.findByLabelText('Change the foods or amounts'));
    await screen.findByRole('option', { name: 'Tahini' });
    await user.selectOptions(screen.getByLabelText('Food 1'), 'f2');
    await user.clear(screen.getByLabelText('Grams of food 1'));
    await user.type(screen.getByLabelText('Grams of food 1'), '30');
    await user.type(screen.getByLabelText('Reason, shown to the person'), 'More fat.');
    await user.click(screen.getByRole('button', { name: 'Save review' }));
    const decision = await screen.findByRole('region', { name: 'Professional review' });
    expect(sent('/review')[0].body).toEqual({
      decision: 'revise',
      reason: 'More fat.',
      revised_items: [{ food_id: 'f2', grams: 30 }],
    });
    expect(within(decision).getByText('Change stopped')).toBeTruthy();
    expect(within(decision).getByText('Failed')).toBeTruthy();
    expect(within(decision).getByText(/person does not see it as a meal/)).toBeTruthy();
    expect(screen.getByRole('region', { name: 'Original suggestion' })).toBeTruthy();
    expect(screen.getByRole('form', { name: 'Your review' })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/\b(un)?safe\b/i);
  });
});

describe('Share code', () => {
  it('asks before it replaces the code', async () => {
    routes[`POST ${D}/share-code/rotate`] = () => [200, { share_code: 'WXYZ-6789' }];
    const user = await start('#/code');
    expect((await screen.findByTestId('share-code')).textContent).toBe('ABCD-2345');
    await user.click(screen.getByRole('button', { name: 'New code…' }));
    expect(sent('/rotate')).toHaveLength(0);
    await user.click(screen.getByRole('button', { name: 'Make a new code' }));
    await waitFor(() => expect(screen.getByTestId('share-code').textContent).toBe('WXYZ-6789'));
  });
});
