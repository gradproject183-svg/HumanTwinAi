/** A dietitian's decision, shown beside the original suggestion and never instead of it (UC23, FR37). */
import type { Review } from '@humantwin/api-client';
import { View } from 'react-native';

import { Notice, Pill } from '@/components/form';
import { TotalsSummary } from '@/components/meal';
import { CheckChips } from '@/components/recommendation';
import { Card, Txt } from '@/components/ui';
import { useReview } from '@/lib/sharing';
import { colors, fonts, space } from '@/theme/tokens';

const DECISION: Record<Review['decision'], string> = {
  approve: 'Approved',
  revise: 'Changed',
  reject: 'Not recommended',
};

export function ReviewCard({ recommendationId, reviewable }: { recommendationId: string; reviewable: boolean }) {
  const { data } = useReview(recommendationId, reviewable);
  return data ? <ReviewView review={data} /> : null;
}

export function ReviewView({ review }: { review: Review }) {
  const rev = review.revision;
  const stopped = !!rev && rev.status !== 'RELEASED' && rev.status !== 'OUTDATED';
  return (
    <Card testID="review">
      <View style={{ flexDirection: 'row', alignItems: 'center', gap: space.sm }}>
        <Txt variant="heading" style={{ flex: 1 }}>
          Dietitian’s review
        </Txt>
        <Pill
          text={stopped ? 'Change stopped' : DECISION[review.decision]}
          tone={stopped || review.decision === 'reject' ? 'warn' : 'ok'}
        />
      </View>
      <Txt variant="bodySmall" style={{ color: colors.ink }}>
        “{review.reason}”
      </Txt>
      <Txt variant="caption">
        {review.reviewer_name}, {new Date(review.reviewed_at).toLocaleString()}. Licence number given:{' '}
        {review.reviewer_license ?? 'none'} (not verified by HumanTwin)
      </Txt>
      {review.decision === 'reject' ? (
        <Notice tone="warn">This meal will not be suggested to you again. The original stays below as a record.</Notice>
      ) : null}
      {rev ? (
        <View style={{ gap: space.sm }} testID={`revision-${rev.status}`}>
          {rev.status === 'OUTDATED' ? (
            <Notice tone="warn">
              {`${rev.outdated_reason ?? 'Your record changed.'} Do not rely on the changed meal until it is checked again.`}
            </Notice>
          ) : null}
          {rev.meal ? (
            <>
              <Txt variant="bodySmall" style={{ color: colors.ink, fontFamily: fonts.bodySemi }}>
                {rev.meal.name}
              </Txt>
              <TotalsSummary totals={rev.meal.totals} testID="revision-totals" />
              {rev.meal.items.map((i, n) => (
                <View key={n} style={{ flexDirection: 'row', gap: space.sm }}>
                  <Txt variant="bodySmall" style={{ color: colors.ink, flex: 1 }}>
                    {i.name}
                  </Txt>
                  <Txt variant="bodySmall">{i.grams} g</Txt>
                </View>
              ))}
              <Txt variant="caption">Checked on version {rev.twin_version} of your twin</Txt>
            </>
          ) : (
            <Notice tone="warn">
              {`The changed meal did not pass your checks, so it is not shown.${rev.message ? ` ${rev.message}` : ''}`}
            </Notice>
          )}
          {rev.note ? <Txt variant="caption">{rev.note}</Txt> : null}
          <CheckChips checks={rev.checks} />
        </View>
      ) : null}
      <Txt variant="caption">The original suggestion is below, unchanged.</Txt>
    </Card>
  );
}
