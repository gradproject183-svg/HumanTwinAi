import type { SharedRecommendation } from '@humantwin/api-client';

import { useQueue } from '../data';
import { totalsLine, when, words } from '../text';
import { Loaded, Notice, Pill } from '../ui';

/** One suggestion in a list: the meal, the number of checks and a link to the full view. */
export function SuggestionRow({ item, showName = true }: { item: SharedRecommendation; showName?: boolean }) {
  const r = item.recommendation;
  const cleared = r.checks.filter((c) => c.result === 'PASSED' || c.result === 'NOT_APPLICABLE').length;
  const stopped = item.review?.decision === 'revise' && item.review.revision?.status !== 'RELEASED' && item.can_review;
  return (
    <section className="card" aria-label={`${r.meal?.name ?? 'Meal'} for ${item.patient_name}`}>
      <div className="line">
        <h2>{r.meal?.name ?? 'Meal'}</h2>
        {r.status === 'OUTDATED' ? <Pill tone="warn">Outdated</Pill> : null}
        {stopped ? <Pill tone="warn">Your change did not pass</Pill> : null}
        {item.review && !stopped ? <Pill>Reviewed</Pill> : null}
      </div>
      <p className="soft">
        {showName ? `${item.patient_name} · ` : ''}
        {r.meal_type ? `${words(r.meal_type)} · ` : ''}
        {when(r.created_at)}
      </p>
      {r.meal ? <p>{totalsLine(r.meal.totals)}</p> : null}
      <div className="line">
        <span className="soft">
          {cleared} of {r.checks.length} checks passed or did not apply
        </span>
        <a href={`#/review/${r.recommendation_id}`}>{item.can_review ? 'Open and review' : 'Open'}</a>
      </div>
    </section>
  );
}

export function QueueScreen() {
  return (
    <>
      <h1>Review queue</h1>
      <Notice>
        Your review is optional. The person already has these suggestions: the app’s fixed checks released them without
        waiting.
      </Notice>
      <Loaded query={useQueue()}>
        {(items) =>
          items.length ? (
            items.map((i) => <SuggestionRow key={i.recommendation.recommendation_id} item={i} />)
          ) : (
            <p>Nothing to review now. Only current suggestions from the last 30 days appear here.</p>
          )
        }
      </Loaded>
    </>
  );
}
