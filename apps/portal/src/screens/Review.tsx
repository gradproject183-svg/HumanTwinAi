import type { Review, ReviewIn, SharedRecommendation } from '@humantwin/api-client';
import { useState, type FormEvent } from 'react';

import { useFoods, useRecommendation, useSendReview } from '../data';
import { DECISION_LABEL, totalsLine, when, words } from '../text';
import { Checks, Loaded, Notice, Pill } from '../ui';

type Item = { food_id: string; name: string; grams: string };

function Original({ item }: { item: SharedRecommendation }) {
  const r = item.recommendation;
  return (
    <section className="card" aria-label="Original suggestion">
      <div className="line">
        <h2>Original: {r.meal?.name ?? 'meal'}</h2>
        {r.status === 'OUTDATED' ? <Pill tone="warn">Outdated</Pill> : <Pill>Released</Pill>}
      </div>
      {r.outdated_reason ? <Notice warn>{r.outdated_reason}</Notice> : null}
      {r.meal ? (
        <>
          <ul>
            {r.meal.items.map((i, n) => (
              <li key={n}>
                {i.name}, {i.grams} g
              </li>
            ))}
          </ul>
          <p>{totalsLine(r.meal.totals)}</p>
        </>
      ) : null}
      <h3>Checks on version {r.twin_version} of the person’s twin</h3>
      <p className="soft">The texts are written to the person, so “your” means theirs.</p>
      <Checks checks={r.checks} />
      {r.reasons.length ? (
        <>
          <h3>Why it was chosen</h3>
          <ul>
            {r.reasons.map((s) => (
              <li key={s.text}>{s.text}</li>
            ))}
          </ul>
        </>
      ) : null}
      {r.limitations.length ? (
        <>
          <h3>Limits</h3>
          <ul>
            {r.limitations.map((s) => (
              <li key={s.text}>{s.text}</li>
            ))}
          </ul>
        </>
      ) : null}
    </section>
  );
}

function Decision({ review }: { review: Review }) {
  const rev = review.revision;
  const stopped = !!rev && rev.status !== 'RELEASED' && rev.status !== 'OUTDATED';
  return (
    <section className="card" aria-label="Professional review">
      <div className="line">
        <h2>Professional review</h2>
        <Pill tone={stopped || review.decision === 'reject' ? 'warn' : 'ok'}>
          {stopped ? 'Change stopped' : DECISION_LABEL[review.decision]}
        </Pill>
      </div>
      <p>{review.reason}</p>
      <p className="soft">
        {review.reviewer_name}, {when(review.reviewed_at)}
        {review.earlier_attempts ? ` · ${review.earlier_attempts} earlier change(s) did not pass the checks` : ''}
      </p>
      {rev ? (
        <>
          {rev.status === 'RELEASED' ? (
            <Notice>The changed meal passed every check. The person sees it beside the original.</Notice>
          ) : rev.status === 'OUTDATED' ? (
            <Notice warn>{rev.outdated_reason}</Notice>
          ) : (
            <Notice warn>
              The changed meal did not pass the checks, so the person does not see it as a meal. {rev.message}
            </Notice>
          )}
          {rev.note ? <p className="soft">{rev.note}</p> : null}
          {rev.meal ? (
            <p>
              {rev.meal.items.map((i) => `${i.name} ${i.grams} g`).join(', ')}. {totalsLine(rev.meal.totals)}
            </p>
          ) : null}
          <Checks checks={rev.checks} />
        </>
      ) : null}
    </section>
  );
}

const CHOICES: { value: ReviewIn['decision']; label: string }[] = [
  { value: 'approve', label: 'Approve it as it is' },
  { value: 'revise', label: 'Change the foods or amounts' },
  { value: 'reject', label: 'Reject it: do not suggest this meal again' },
];

function ReviewForm({ item }: { item: SharedRecommendation }) {
  const send = useSendReview(item.recommendation.recommendation_id);
  const [decision, setDecision] = useState<ReviewIn['decision'] | null>(null);
  const [reason, setReason] = useState('');
  const [items, setItems] = useState<Item[]>(() =>
    (item.recommendation.meal?.items ?? []).map((i) => ({ food_id: i.food_id, name: i.name, grams: String(i.grams) })),
  );
  const foods = useFoods(decision === 'revise');
  const options = new Map((foods.data ?? []).map((f) => [f.food_id, f.name]));
  items.forEach((i) => i.food_id && !options.has(i.food_id) && options.set(i.food_id, i.name));

  const change = (n: number, over: Partial<Item>) => setItems(items.map((i, k) => (k === n ? { ...i, ...over } : i)));
  const complete = items.length > 0 && items.every((i) => i.food_id && Number(i.grams) > 0 && Number(i.grams) <= 2000);
  const ready = !!decision && reason.trim().length >= 3 && (decision !== 'revise' || complete);

  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (!decision || !ready) return;
    send.mutate({
      decision,
      reason: reason.trim(),
      ...(decision === 'revise'
        ? { revised_items: items.map((i) => ({ food_id: i.food_id, grams: Number(i.grams) })) }
        : {}),
    });
  };

  return (
    <form className="card" onSubmit={submit} aria-label="Your review">
      <h2>Your review</h2>
      <fieldset>
        <legend className="soft">Decision</legend>
        {CHOICES.map((c) => (
          <label className="radio" key={c.value}>
            <input
              type="radio"
              name="decision"
              value={c.value}
              checked={decision === c.value}
              onChange={() => setDecision(c.value)}
            />
            {c.label}
          </label>
        ))}
      </fieldset>
      {decision === 'revise' ? (
        <>
          <Notice>
            A change is checked like a new suggestion, against everything in the person’s record. The person sees it as
            a meal only if it passes.
          </Notice>
          {foods.error ? <p role="alert">{foods.error.message}</p> : null}
          {items.map((i, n) => (
            <div className="food" key={n}>
              <label>
                Food {n + 1}
                <select value={i.food_id} onChange={(e) => change(n, { food_id: e.target.value })}>
                  <option value="">Choose a food</option>
                  {[...options].map(([id, name]) => (
                    <option key={id} value={id}>
                      {name}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Grams
                <input
                  type="number"
                  min={1}
                  max={2000}
                  step="any"
                  aria-label={`Grams of food ${n + 1}`}
                  value={i.grams}
                  onChange={(e) => change(n, { grams: e.target.value })}
                />
              </label>
              <button
                type="button"
                className="quiet"
                aria-label={`Remove food ${n + 1}`}
                onClick={() => setItems(items.filter((_, k) => k !== n))}>
                Remove
              </button>
            </div>
          ))}
          <button
            type="button"
            className="secondary"
            disabled={items.length >= 20}
            onClick={() => setItems([...items, { food_id: '', name: '', grams: '' }])}>
            Add a food
          </button>
        </>
      ) : null}
      <label>
        Reason, shown to the person
        <textarea value={reason} maxLength={1000} onChange={(e) => setReason(e.target.value)} />
      </label>
      {send.error ? <p role="alert">{send.error.message}</p> : null}
      <button disabled={!ready || send.isPending}>{send.isPending ? 'Checking…' : 'Save review'}</button>
      <p className="soft">Your name, licence number and the time are saved with it. The original stays unchanged.</p>
    </form>
  );
}

export function ReviewScreen({ id }: { id: string }) {
  return (
    <>
      <a href="#/queue">Review queue</a>
      <Loaded query={useRecommendation(id)}>
        {(item) => (
          <>
            <h1>
              {item.recommendation.meal_type ? words(item.recommendation.meal_type) : 'Meal'} for {item.patient_name}
            </h1>
            <p className="soft">Suggested {when(item.recommendation.created_at)}</p>
            <div className="two">
              <Original item={item} />
              <div style={{ display: 'grid', gap: 16, minWidth: 0 }}>
                {item.review ? <Decision review={item.review} /> : null}
                {item.can_review ? <ReviewForm key={item.review?.earlier_attempts ?? 'first'} item={item} /> : null}
                {!item.can_review && !item.review ? (
                  <Notice warn>This suggestion is outdated, so it can no longer be reviewed.</Notice>
                ) : null}
              </div>
            </div>
          </>
        )}
      </Loaded>
    </>
  );
}
