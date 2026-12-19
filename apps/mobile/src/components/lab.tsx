/**
 * Twin Lab panels (INC-06, UI04): day totals, weight over weeks, blood-sugar load. "As it is" is grey and dashed,
 * "with the swap" is teal, and each number is also written as text, so no meaning rests on colour or on the drawing.
 */
import type { MealLoad, SimMeal, Simulation } from '@humantwin/api-client';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View, type LayoutChangeEvent } from 'react-native';
import Animated, { useAnimatedStyle, withTiming } from 'react-native-reanimated';
import Svg, { Circle, Line, Path, Text as SvgText } from 'react-native-svg';

import { weightScale } from '@/components/charts';
import { Button, Choice, Notice, Pill } from '@/components/form';
import { SourceLink } from '@/components/meal';
import { CheckChips, Section } from '@/components/recommendation';
import { Card, Txt } from '@/components/ui';
import {
  BAND_LABEL,
  OUTCOME,
  SIDE_STATUS,
  barMax,
  biggerText,
  checksLine,
  loadText,
  referenceText,
  sideValue,
  weightAt,
  weightSummary,
  type Compared,
  type WeightEffect,
  type Weeks,
} from '@/lib/lab';
import { describeNutrient, formatAmount, shortName } from '@/lib/meals';
import { FIX } from '@/lib/recommend';
import { colors, fonts, minTouch, radius, space } from '@/theme/tokens';

type Model = NonNullable<Simulation['day']>['model'];
type Side = 'a' | 'b';

const strong = { color: colors.ink, fontFamily: fonts.bodySemi } as const;

/** Which line or bar belongs to which meal: shape and word, not colour alone. */
function Key({ side, text }: { side: Side; text: string }) {
  return (
    <View style={styles.key}>
      <View style={[styles.swatch, side === 'a' ? styles.swatchA : styles.swatchB]} />
      <Txt variant="caption" style={{ color: colors.ink }}>
        {text}
      </Txt>
    </View>
  );
}

// ---- The two meals and their checks ----

export function MealSide({ side, meal }: { side: Side; meal: SimMeal }) {
  const outcome = OUTCOME[meal.outcome];
  return (
    <Card testID={`side-${side}`}>
      <Key side={side} text={side === 'a' ? 'As it is' : 'To try'} />
      <Txt variant="heading">{meal.name}</Txt>
      <Txt variant="bodySmall">{describeNutrient(meal.energy)}</Txt>
      {outcome ? <Pill text={outcome} tone="warn" /> : null}
      {meal.rule_broken ? <Notice tone="warn">{meal.rule_broken}</Notice> : null}
      {outcome ? (
        <CheckChips checks={meal.checks} />
      ) : (
        <>
          <Txt variant="caption" testID={`checks-line-${side}`}>
            {checksLine(meal.checks)}
          </Txt>
          <Section title="Reasons and sources of the checks" testID={`checks-${side}`}>
            <CheckChips checks={meal.checks} />
          </Section>
        </>
      )}
      <Section title={`Foods (${meal.items.length})`} testID={`foods-${side}`}>
        {meal.items.map((i) => (
          <View key={i.food_id + i.name} style={styles.row}>
            <Txt variant="bodySmall" style={{ color: colors.ink, flex: 1 }}>
              {shortName(i.name)}
            </Txt>
            <Txt variant="bodySmall">{i.grams} g</Txt>
          </View>
        ))}
        {meal.kind === 'catalogue' && !meal.reviewed ? (
          <Txt variant="caption">This recipe has not been reviewed by a dietitian yet.</Txt>
        ) : null}
      </Section>
    </Card>
  );
}

// ---- Today ----

function MorphBar({ c, side }: { c: Compared; side: Side }) {
  const max = barMax(c);
  const share = (v: number | null) => `${Math.min(100, (100 * (v ?? 0)) / max)}%` as const;
  const value = (100 * (c[side].value ?? 0)) / max;
  const width = useAnimatedStyle(() => ({ width: `${withTiming(value, { duration: 450 })}%` }));
  const from = c.lower ?? 0;
  const to = c.upper ?? max;
  const zone = { left: share(from), width: share(Math.max(to - from, max * 0.01)) };
  return (
    <View style={styles.track}>
      <View style={[styles.zone, zone]} />
      <Animated.View style={[styles.bar, side === 'a' ? styles.barA : styles.barB, width]} />
    </View>
  );
}

export function DayPanel({ sim }: { sim: Simulation }) {
  const [side, setSide] = useState<Side>('b');
  const day = sim.day!;
  return (
    <Card testID="panel-day">
      <Txt variant="heading">The day’s totals</Txt>
      <Txt variant="bodySmall">
        {day.date},{' '}
        {day.other_meals === 0
          ? 'with no other logged meal'
          : `with ${day.other_meals} other logged ${day.other_meals === 1 ? 'meal' : 'meals'}`}
        . Switch to see the bars move.
      </Txt>
      <Choice
        options={[
          { value: 'a', label: 'As it is' },
          { value: 'b', label: 'With the swap' },
        ]}
        value={side}
        onChange={(s) => setSide(s ?? 'b')}
      />
      {day.references_note ? <Notice>{day.references_note}</Notice> : null}
      {day.compared.map((c) => (
        <View key={c.nutrient + c.kind} style={{ gap: space.xs }} testID={`day-${c.nutrient}`}>
          <View style={styles.head}>
            <Txt variant="bodySmall" style={strong}>
              {c.label}
            </Txt>
            <Txt variant="caption">{referenceText(c)}</Txt>
          </View>
          <MorphBar c={c} side={side} />
          {(['a', 'b'] as const).map((s) => (
            <Txt key={s} variant="caption" style={s === side ? { color: colors.ink } : undefined}>
              {s === 'a' ? 'As it is' : 'With the swap'}: {sideValue(c, c[s])}, {SIDE_STATUS[c[s].status]}
            </Txt>
          ))}
        </View>
      ))}
      {day.compared.length ? (
        <Txt variant="caption">
          The shaded part is the daily reference. A day that is not finished can still be below it. Dietary Reference
          Intakes are for healthy people and are not personal advice.
        </Txt>
      ) : null}
      <Section title="All nutrients of the day" testID="day-all">
        {day.totals.map((t) => (
          <View key={t.key} style={styles.nutrient}>
            <Txt variant="bodySmall" style={strong}>
              {t.label}
            </Txt>
            <Txt variant="caption">As it is: {describeNutrient(t.a)}</Txt>
            <Txt variant="caption">With the swap: {describeNutrient(t.b)}</Txt>
          </View>
        ))}
      </Section>
      <ModelDrawer model={day.model} />
    </Card>
  );
}

// ---- Weeks ----

const WEEKS: { value: `${Weeks}`; label: string }[] = [
  { value: '4', label: '4 weeks' },
  { value: '8', label: '8 weeks' },
  { value: '12', label: '12 weeks' },
];

function TimesPerWeek({ value, onChange }: { value: number; onChange: (n: number) => void }) {
  return (
    <View style={{ gap: space.xs }}>
      <Txt variant="caption" style={strong}>
        Swaps per week
      </Txt>
      <View style={styles.times} accessibilityRole="radiogroup">
        {[1, 2, 3, 4, 5, 6, 7].map((n) => {
          const on = n === value;
          return (
            <Pressable
              key={n}
              testID={`times-${n}`}
              accessibilityRole="radio"
              accessibilityState={{ checked: on }}
              accessibilityLabel={`${n} per week`}
              onPress={() => onChange(n)}
              style={[styles.time, on && styles.timeOn]}>
              <Txt
                variant="bodySmall"
                style={on ? styles.timeTextOn : { color: colors.ink }}
                maxFontSizeMultiplier={1.4}>
                {n}
              </Txt>
            </Pressable>
          );
        })}
      </View>
    </View>
  );
}

function WeightBand({ w, times, weeks }: { w: WeightEffect; times: number; weeks: Weeks }) {
  const [width, setWidth] = useState(320);
  const [picked, setPicked] = useState<number | null>(null);
  const days = weeks * 7;
  const swap = w.options[times - 1].line;
  const now = w.current!;
  const seen = w.measurements.filter((m) => m.day <= days);
  const height = 210;
  const box = { l: 36, r: 12, t: 12, b: 26 };
  // one scale for all choices, so changing the number of swaps moves the line and not the axis
  const every = w.options.flatMap((o) => [o.line.low[days], o.line.high[days]]);
  const [lo, hi] = weightScale([...every, now.low[days], now.high[days], w.start_kg!, ...seen.map((m) => m.kg)], null);
  const x = (d: number) => box.l + (d / days) * (width - box.l - box.r);
  const y = (v: number) => box.t + ((hi - v) / (hi - lo)) * (height - box.t - box.b);
  const steps = Array.from({ length: days + 1 }, (_, d) => d);
  const line = (v: number[]) => steps.map((d) => `${d ? 'L' : 'M'}${x(d).toFixed(1)},${y(v[d]).toFixed(1)}`).join('');
  const area = (b: { low: number[]; high: number[] }) =>
    `${line(b.high)}${[...steps].reverse().map((d) => `L${x(d).toFixed(1)},${y(b.low[d]).toFixed(1)}`).join('')}Z`; // prettier-ignore
  const at = Math.min(picked ?? weeks, weeks);
  const ticks = Array.from({ length: weeks + 1 }, (_, i) => i);
  return (
    <View
      testID="weight-band"
      style={{ gap: space.sm }}
      onLayout={(e: LayoutChangeEvent) => setWidth(Math.round(e.nativeEvent.layout.width))}>
      <View accessibilityLiveRegion="polite" testID="band-readout">
        <Txt variant="bodySmall" style={strong}>
          {at === 0 ? 'At the start' : `After ${at} ${at === 1 ? 'week' : 'weeks'}`}
        </Txt>
        <Txt variant="caption" style={{ color: colors.ink }}>
          With the swap: {weightAt(swap, at * 7)}
        </Txt>
        <Txt variant="caption" style={{ color: colors.ink }}>
          Today’s pattern: {weightAt(now, at * 7)}
        </Txt>
      </View>
      <View>
        <Svg
          width={width}
          height={height}
          accessibilityLabel={`Estimated weight over ${weeks} weeks. With the swap ${weightAt(swap, days)}. With today’s pattern ${weightAt(now, days)}.`}>
          {[lo, Math.round((lo + hi) / 2), hi].map((v) => (
            <Line key={`l${v}`} x1={box.l} x2={width - box.r} y1={y(v)} y2={y(v)} stroke={colors.border} />
          ))}
          {[lo, Math.round((lo + hi) / 2), hi].map((v) => (
            <SvgText
              key={`t${v}`}
              x={box.l - 6}
              y={y(v) + 4}
              fontSize={12}
              textAnchor="end"
              fill={colors.inkSoft}
              fontFamily={fonts.body}>
              {v}
            </SvgText>
          ))}
          <Path d={area(now)} fill={colors.grey} fillOpacity={0.14} />
          <Path d={area(swap)} fill={colors.twin} fillOpacity={0.18} />
          <Path d={line(now.mid)} stroke={colors.inkSoft} strokeWidth={2} strokeDasharray="5 4" fill="none" />
          <Path d={line(swap.mid)} stroke={colors.twin} strokeWidth={2.5} fill="none" />
          <Line x1={x(at * 7)} x2={x(at * 7)} y1={box.t} y2={height - box.b} stroke={colors.inkSoft} strokeWidth={1} />
          <Circle
            cx={x(at * 7)}
            cy={y(now.mid[at * 7])}
            r={4}
            fill={colors.inkSoft}
            stroke={colors.surface}
            strokeWidth={2}
          />
          <Circle
            cx={x(at * 7)}
            cy={y(swap.mid[at * 7])}
            r={5}
            fill={colors.twin}
            stroke={colors.surface}
            strokeWidth={2}
          />
          {seen.map((m) => (
            <Circle
              key={m.measured_at}
              cx={x(m.day)}
              cy={y(m.kg)}
              r={4.5}
              fill={colors.ink}
              stroke={colors.surface}
              strokeWidth={2}
            />
          ))}
          <SvgText x={box.l} y={height - 6} fontSize={12} fill={colors.inkSoft} fontFamily={fonts.body}>
            Start
          </SvgText>
          <SvgText
            x={width - box.r}
            y={height - 6}
            fontSize={12}
            textAnchor="end"
            fill={colors.inkSoft}
            fontFamily={fonts.body}>
            {weeks} weeks
          </SvgText>
        </Svg>
        <View style={[StyleSheet.absoluteFill, { flexDirection: 'row', paddingLeft: box.l - 12 }]}>
          {ticks.map((t) => (
            <Pressable
              key={t}
              testID={`week-${t}`}
              accessibilityRole="button"
              accessibilityLabel={`Week ${t}: with the swap ${weightAt(swap, t * 7)}`}
              onPress={() => setPicked(t)}
              style={{ flex: 1 }}
            />
          ))}
        </View>
      </View>
      <View style={styles.keys}>
        <Key side="a" text="Today’s pattern" />
        <Key side="b" text="With the swap" />
        {seen.length ? <Txt variant="caption">● Weight you logged</Txt> : null}
      </View>
      <Txt variant="caption">The shaded bands show the range. Tap a week to read it.</Txt>
    </View>
  );
}

export function WeightPanel({
  sim,
  times,
  weeks,
  onTimes,
  onWeeks,
}: {
  sim: Simulation;
  times: number;
  weeks: Weeks;
  onTimes: (n: number) => void;
  onWeeks: (n: Weeks) => void;
}) {
  const router = useRouter();
  const w = sim.weight!;
  if (w.status === 'not_run') {
    const fix = w.reasons.find((r) => r.fix)?.fix;
    return (
      <Card testID="panel-weight">
        <Txt variant="heading">Weight over weeks</Txt>
        <Notice tone="warn">
          <View testID="gate" style={{ gap: space.sm }}>
            <Txt variant="bodySmall" style={strong}>
              The weight model was not run
            </Txt>
            {w.reasons.map((r) => (
              <Txt key={r.code} variant="bodySmall" style={{ color: colors.ink }}>
                {r.text}
              </Txt>
            ))}
          </View>
        </Notice>
        {fix ? (
          <>
            <Button testID="gate-fix" title={LAB_FIX[fix].label} onPress={() => router.push(LAB_FIX[fix].href)} />
            <Txt variant="caption">After saving, run the comparison again.</Txt>
          </>
        ) : null}
        <ModelDrawer model={w.model} />
      </Card>
    );
  }
  const option = w.options[times - 1];
  return (
    <Card testID="panel-weight">
      <Txt variant="heading">Weight over weeks</Txt>
      {w.cautions.length ? (
        <Notice tone="warn">
          <View testID="cautions" style={{ gap: space.xs }}>
            <Txt variant="bodySmall" style={strong}>
              The model may not apply to you
            </Txt>
            {w.cautions.map((r) => (
              <Txt key={r.code} variant="bodySmall" style={{ color: colors.ink }}>
                {r.text}
              </Txt>
            ))}
          </View>
        </Notice>
      ) : null}
      <TimesPerWeek value={times} onChange={onTimes} />
      <Choice options={WEEKS} value={`${weeks}`} onChange={(v) => onWeeks(Number(v ?? weeks) as Weeks)} />
      <Txt variant="body" testID="weight-summary" accessibilityLiveRegion="polite">
        {weightSummary(w, times, weeks)}
      </Txt>
      <WeightBand w={w} times={times} weeks={weeks} />
      <Notice>This is an estimate for planning, not a promise. Bodies respond differently.</Notice>
      {w.current_measured && option.measured ? (
        <View testID="measured" style={{ gap: space.xs }}>
          <Txt variant="bodySmall" style={strong}>
            Against the {w.current_measured.count === 1 ? 'weight' : `${w.current_measured.count} weights`} you logged
            since
          </Txt>
          {(
            [
              ['Today’s pattern', w.current_measured],
              ['With the swap', option.measured],
            ] as const
          ).map(([name, m]) => (
            <Txt key={name} variant="caption">
              {name}: {m.mean_absolute_error_kg} kg away on average, {m.inside_band} of {m.count} inside the band
            </Txt>
          ))}
          <Txt variant="caption">
            Weight also changes from day to day with water and food, so one measurement says little.
          </Txt>
        </View>
      ) : null}
      <ModelDrawer model={w.model} />
    </Card>
  );
}

const LAB_FIX = {
  about: FIX.about,
  conditions: { label: 'Add your health conditions', href: '/profile/conditions' },
} as const;

// ---- Blood-sugar load ----

function LoadGauge({ m, cut, max }: { m: MealLoad; cut: { low: number; high: number }; max: number }) {
  const at = (v: number) => `${Math.min(100, (100 * v) / max)}%` as const;
  return (
    <View style={styles.gauge} accessibilityElementsHidden importantForAccessibility="no-hide-descendants">
      <View style={styles.gaugeTrack}>
        <View style={[styles.gaugeZone, { width: at(cut.low), backgroundColor: colors.surfaceAlt }]} />
        <View style={[styles.gaugeZone, { width: at(cut.high - cut.low), backgroundColor: '#BFE0E3' }]} />
        <View style={[styles.gaugeZone, { flex: 1, backgroundColor: '#8CC7CB' }]} />
      </View>
      {m.load !== null ? (
        <>
          <View
            style={[
              styles.gaugeRange,
              { left: at(m.low ?? 0), width: at(Math.max((m.high ?? 0) - (m.low ?? 0), 0.4)) },
            ]}
          />
          <View style={[styles.gaugePin, { left: at(m.load) }]} />
        </>
      ) : null}
      <View style={styles.gaugeLabels}>
        <Txt variant="caption">Low to {cut.low}</Txt>
        <Txt variant="caption">High from {cut.high}</Txt>
      </View>
    </View>
  );
}

type LoadProps = { side: Side; m: MealLoad; cut: { low: number; high: number }; max: number };

function LoadSide({ side, m, cut, max }: LoadProps) {
  return (
    <View style={{ gap: space.sm }} testID={`load-${side}`}>
      <Key side={side} text={side === 'a' ? 'As it is' : 'To try'} />
      <View style={styles.head}>
        <Txt variant="number">{loadText(m)}</Txt>
        {m.band ? <Pill text={BAND_LABEL[m.band]} tone="neutral" /> : null}
      </View>
      <LoadGauge m={m} cut={cut} max={max} />
      {m.unknown_foods.length ? (
        <Txt variant="caption">
          Not counted, because the value is unknown: {m.unknown_foods.map(shortName).join(', ')}.
          {m.unknown_carbs_g !== null
            ? ` They hold ${formatAmount(m.unknown_carbs_g, 'g')} of carbohydrate, so the load could be up to ${Math.round(
                (m.high ?? 0) + m.unknown_carbs_g,
              )}.`
            : ''}
        </Txt>
      ) : null}
      <Section title="Food by food" testID={`load-foods-${side}`}>
        {m.foods.map((f, i) => (
          <View key={`${f.name}${i}`} style={styles.nutrient}>
            <Txt variant="bodySmall" style={strong}>
              {shortName(f.name)}, {f.grams} g
            </Txt>
            {f.load === null ? (
              <Txt variant="caption">Unknown. {f.why_unknown}</Txt>
            ) : f.gi ? (
              <>
                <Txt variant="caption">
                  Load {loadText({ ...f, complete: true })}: index {f.gi.gi} ({f.gi.low}–{f.gi.high}) ×{' '}
                  {f.available_carbs_g} g available carbohydrate
                </Txt>
                <Txt variant="caption">
                  Tested food: {f.gi.item}
                  {f.gi.note ? `. ${f.gi.note}` : ''}
                </Txt>
              </>
            ) : (
              <Txt variant="caption">Load 0: no available carbohydrate</Txt>
            )}
          </View>
        ))}
      </Section>
    </View>
  );
}

export function LoadPanel({ sim }: { sim: Simulation }) {
  const g = sim.glycemic!;
  const max = Math.max(40, 1.15 * Math.max(g.a.high ?? 0, g.b.high ?? 0)); // one scale, so the bars can be compared
  return (
    <Card testID="panel-load">
      <Txt variant="heading">Blood-sugar load</Txt>
      <Txt variant="bodySmall">
        Glycemic load estimates how much a meal tends to raise blood sugar, from the kind and amount of carbohydrate.
      </Txt>
      <LoadSide side="a" m={g.a} cut={g.cut_offs} max={max} />
      <LoadSide side="b" m={g.b} cut={g.cut_offs} max={max} />
      <Txt variant="body" testID="load-summary">
        {biggerText(g.bigger)}
      </Txt>
      <Notice>
        Population average from GI tables; your personal response can differ. The low and high marks were set for one
        serving of one food, so a whole meal often passes the high mark.
      </Notice>
      <ModelDrawer model={g.model} />
    </Card>
  );
}

// ---- How it was worked out ----

export function ModelDrawer({ model }: { model: Model }) {
  return (
    <View style={styles.model} testID={`model-${model.model_id}`}>
      <Txt variant="caption" style={strong}>
        {model.name}
      </Txt>
      <Txt variant="caption">Made for: {model.population}</Txt>
      <Section title="Assumptions, doubt and sources" testID={`drawer-${model.model_id}`}>
        <Txt variant="bodySmall">{model.what}</Txt>
        {model.assumptions.length ? (
          <Txt variant="bodySmall" style={strong}>
            What this run assumes
          </Txt>
        ) : null}
        {model.assumptions.map((a) => (
          <Txt key={a} variant="bodySmall">
            • {a}
          </Txt>
        ))}
        <Txt variant="bodySmall" style={strong}>
          How sure it is
        </Txt>
        <Txt variant="bodySmall">{model.uncertainty}</Txt>
        <Txt variant="bodySmall" style={strong}>
          Sources
        </Txt>
        {model.references.map((r) => (
          <SourceLink key={r.url + r.name} url={r.url} label={r.name} />
        ))}
        <Txt variant="caption">
          Model {model.model_id}, version {model.model_version}
        </Txt>
      </Section>
    </View>
  );
}

const styles = StyleSheet.create({
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingVertical: space.xs },
  head: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    justifyContent: 'space-between',
    alignItems: 'center',
    gap: space.xs,
  },
  key: { flexDirection: 'row', alignItems: 'center', gap: space.sm },
  keys: { flexDirection: 'row', flexWrap: 'wrap', columnGap: space.md, rowGap: space.xs },
  swatch: { width: 20, height: 0, borderTopWidth: 3 },
  swatchA: { borderColor: colors.inkSoft, borderStyle: 'dashed' },
  swatchB: { borderColor: colors.twin },
  track: { height: 14, borderRadius: 4, backgroundColor: colors.bg, overflow: 'hidden', justifyContent: 'center' },
  zone: { position: 'absolute', top: 0, bottom: 0, backgroundColor: '#C9E4E8' },
  bar: { height: 8, borderTopRightRadius: 4, borderBottomRightRadius: 4 },
  barA: { backgroundColor: colors.inkSoft },
  barB: { backgroundColor: colors.twin },
  nutrient: { gap: 2, paddingVertical: space.xs },
  times: { flexDirection: 'row', gap: space.xs },
  time: {
    flex: 1,
    minHeight: minTouch,
    alignItems: 'center',
    justifyContent: 'center',
    borderRadius: radius.button,
    borderWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.surface,
  },
  timeOn: { backgroundColor: colors.twin, borderColor: colors.twin },
  timeTextOn: { color: colors.surface, fontFamily: fonts.bodySemi },
  gauge: { gap: space.xs, paddingTop: 6 },
  gaugeTrack: { flexDirection: 'row', height: 14, borderRadius: 7, overflow: 'hidden', gap: 2 },
  gaugeZone: { height: 14 },
  gaugeRange: { position: 'absolute', top: 11, height: 4, borderRadius: 2, backgroundColor: colors.ink, opacity: 0.45 },
  gaugePin: {
    position: 'absolute',
    top: 2,
    width: 4,
    marginLeft: -2,
    height: 22,
    borderRadius: 2,
    backgroundColor: colors.ink,
  },
  gaugeLabels: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between' },
  model: {
    borderTopWidth: StyleSheet.hairlineWidth,
    borderTopColor: colors.border,
    paddingTop: space.sm,
    gap: space.xs,
  },
});
