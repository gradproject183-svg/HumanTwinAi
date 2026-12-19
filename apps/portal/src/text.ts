/** Wording shared by the screens. The same words as in the app. */
import type { RecommendationCheck, Review, ShareScope, Totals } from '@humantwin/api-client';

export const SCOPE_LABEL: Record<ShareScope, string> = {
  profile: 'Profile',
  meals: 'Meals',
  daily_records: 'Daily records',
  medications: 'Medicines',
  recommendations: 'Suggestions',
};
export const SCOPES = Object.keys(SCOPE_LABEL) as ShareScope[];

export const CHECK_LABEL: Record<RecommendationCheck['check_type'], string> = {
  foods_known: 'Foods known',
  allergies: 'Allergies',
  medicines: 'Medicines',
  clinical_limits: 'Nutrition limits',
  twin_version: 'Twin version',
};
export const RESULT_LABEL: Record<RecommendationCheck['result'], string> = {
  PASSED: 'Passed',
  FAILED: 'Failed',
  UNRESOLVED: 'Unresolved',
  NOT_APPLICABLE: 'Not applicable',
  ERROR: 'Could not run',
};
export const DECISION_LABEL: Record<Review['decision'], string> = {
  approve: 'Approved',
  revise: 'Changed',
  reject: 'Not recommended',
};

export const when = (iso: string) => new Date(iso).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
export const words = (s: string) => {
  const t = s.replaceAll('_', ' ').toLowerCase();
  return t.charAt(0).toUpperCase() + t.slice(1);
};

const MAIN = ['energy_kcal', 'protein', 'carbohydrate', 'fat', 'sodium'];
/** Main amounts in one line. A missing value is "unknown", and a partial sum says "at least". */
export function totalsLine(t: Totals): string {
  return t.nutrients
    .filter((n) => MAIN.includes(n.key))
    .map((n) => {
      if (n.value === null) return `${n.label} unknown`;
      return `${n.label} ${n.complete ? '' : 'at least '}${Math.round(n.value * 10) / 10} ${n.unit}`;
    })
    .join(' · ');
}
