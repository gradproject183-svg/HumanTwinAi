/** Wording and small rules for Twin Lab. The server computes everything; this only presents it, never as a promise. */
import type { MealLoad, SimMeal, SimulateIn, Simulation } from '@humantwin/api-client';

import { CHECK_LABEL, RESULT_LABEL } from '@/lib/recommend';

export type MealRef = SimulateIn['a'];
export type Compared = NonNullable<Simulation['day']>['compared'][number];
export type WeightEffect = NonNullable<Simulation['weight']>;
export type Weeks = 4 | 8 | 12;

/** "logged:<id>" or "catalogue:<id>" in a link, so any screen can open the lab with a meal chosen. */
export function parseRef(text: string | string[] | undefined): MealRef | null {
  const m = /^(logged|catalogue):([0-9a-f-]{36})$/i.exec(typeof text === 'string' ? text : '');
  return m ? { kind: m[1] as MealRef['kind'], id: m[2] } : null;
}

export const refText = (r: MealRef | null) => (r ? `${r.kind}:${r.id}` : '');

/** Shown only when something needs attention; there is no badge that reads as an overall verdict. */
export const OUTCOME: Record<SimMeal['outcome'], string | null> = {
  checks_passed: null,
  not_cleared: 'Could not be fully checked',
  blocked: 'Blocked',
  not_checked: 'Checks did not run',
};

/** "Passed: foods known, allergies. Not applicable: medicines." */
export function checksLine(checks: SimMeal['checks']): string {
  const results = [...new Set(checks.map((c) => c.result))];
  return results
    .map((r) => {
      const names = checks.filter((c) => c.result === r).map((c) => CHECK_LABEL[c.check_type].toLowerCase());
      return `${RESULT_LABEL[r]}: ${names.join(', ')}.`;
    })
    .join(' ');
}

export const SIDE_STATUS: Record<Compared['a']['status'], string> = {
  below: 'below the reference',
  within: 'within the reference',
  above: 'above the reference',
  unknown: 'not fully known',
};

const num = (n: number, digits = 0) =>
  n.toLocaleString('en-US', { minimumFractionDigits: digits, maximumFractionDigits: digits });

const short = (unit: string) => (unit.startsWith('%') ? '%' : ` ${unit}`);

/** "1,850 kcal", "at least 900 mg", "unknown". */
export function sideValue(c: Pick<Compared, 'unit'>, side: Compared['a']): string {
  if (side.value === null) return 'unknown';
  const digits = c.unit === 'kcal' || c.unit === 'mg' ? 0 : 1;
  return `${side.complete ? '' : 'at least '}${num(side.value, digits)}${short(c.unit)}`;
}

export function referenceText(c: Pick<Compared, 'lower' | 'upper' | 'unit'>): string {
  const unit = c.unit.startsWith('%') ? '% of the day’s energy' : ` ${c.unit}`;
  if (c.lower !== null && c.upper !== null)
    return c.lower === c.upper ? `About ${num(c.lower)}${unit}` : `${num(c.lower)}–${num(c.upper)}${unit}`;
  return c.upper !== null ? `Up to ${num(c.upper)}${unit}` : `At least ${num(c.lower ?? 0)}${unit}`;
}

/** The end of the bar's scale: room for both days and the reference. */
export function barMax(c: Compared): number {
  return Math.max(c.a.value ?? 0, c.b.value ?? 0, c.upper ?? 0, c.lower ?? 0, 1) * 1.1;
}

const kg = (n: number) => num(Math.abs(n), 1);

/** "about 2.2 kg lower (range 1.8 to 2.5 kg lower)". A range that crosses zero names both directions. */
export function differenceText(d: { kg: number; low: number; high: number }): string {
  const word = (n: number) => (n < 0 ? 'lower' : 'higher');
  if (Math.abs(d.low) < 0.05 && Math.abs(d.high) < 0.05) return 'about the same';
  const middle = Math.abs(d.kg) < 0.05 ? 'about the same' : `about ${kg(d.kg)} kg ${word(d.kg)}`;
  if (d.low < 0 && d.high > 0) return `${middle} (range ${kg(d.low)} kg lower to ${kg(d.high)} kg higher)`;
  const [near, far] = Math.abs(d.low) < Math.abs(d.high) ? [d.low, d.high] : [d.high, d.low];
  return `${middle} (range ${kg(near)} to ${kg(far)} kg ${word(far)})`;
}

export const timesText = (n: number) => (n === 7 ? 'every day' : n === 1 ? 'once a week' : `${n} times a week`);

export function weightSummary(w: WeightEffect, times: number, weeks: Weeks): string {
  const d = w.options.find((o) => o.times_per_week === times)?.difference.find((x) => x.weeks === weeks);
  if (!d) return '';
  return `If you made this swap ${timesText(times)}, the model puts your weight after ${weeks} weeks at ${differenceText(
    d,
  )}, compared with keeping today’s pattern.`;
}

export function weightAt(line: { mid: number[]; low: number[]; high: number[] }, day: number): string {
  return `${num(line.mid[day], 1)} kg (${num(line.low[day], 1)}–${num(line.high[day], 1)})`;
}

export const BAND_LABEL = { low: 'Low', medium: 'Medium', high: 'High' } as const;

/** "34 (range 28–39)", "at least 12", or "unknown". Never zero for a food without a tested index. */
export function loadText(m: Pick<MealLoad, 'load' | 'low' | 'high' | 'complete'>): string {
  if (m.load === null) return 'unknown';
  const range = m.low !== m.high ? ` (range ${num(m.low ?? 0)}–${num(m.high ?? 0)})` : '';
  return `${m.complete ? '' : 'at least '}${num(m.load)}${range}`;
}

export function biggerText(bigger: 'a' | 'b' | 'unclear'): string {
  if (bigger === 'unclear') return 'The ranges overlap or a food is unknown, so neither meal can be called larger.';
  return bigger === 'a'
    ? 'The meal as it is has the larger estimated load, over the whole range.'
    : 'The meal to try has the larger estimated load, over the whole range.';
}
