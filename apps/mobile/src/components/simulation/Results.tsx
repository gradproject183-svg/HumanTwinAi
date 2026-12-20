import { useEffect, useState } from 'react';
import { View, Pressable } from 'react-native';
import Animated, { useAnimatedStyle, useReducedMotion, useSharedValue, withTiming } from 'react-native-reanimated';
import Svg, { Circle, Line, Path, Text as SvgText } from 'react-native-svg';

import { Button, Notice, Pill } from '@/components/form';
import { SourceLink } from '@/components/meal';
import { Card, Txt } from '@/components/ui';
import {
  canShowOutputs,
  isMock,
  type DayEffect,
  type GlycemicMeal,
  type MealChecks,
  type Nutrient,
  type Run,
  type Trajectory,
  type WeightEffect,
} from '@/lib/simulation';
import { colors, fonts, radius, space } from '@/theme/tokens';

const currentColor = colors.ink;
const changeColor = '#087A78';
const display = (v: number | null | undefined, unit = '') =>
  v === null || v === undefined || !Number.isFinite(v) ? 'Unknown' : `${Number(v.toFixed(2))}${unit ? ` ${unit}` : ''}`;
const humanize = (s: string) => s.replace(/_/g, ' ');
const checkLabels: Record<string, string> = {
  foods_known: 'Foods known',
  allergies: 'Allergies',
  medicines: 'Medicines',
  clinical_limits: 'Nutrition limits',
  twin_version: 'Twin version',
};
const checkResults: Record<string, string> = {
  PASSED: 'Passed',
  FAILED: 'Failed',
  UNRESOLVED: 'Unresolved',
  NOT_APPLICABLE: 'Not applicable',
  ERROR: 'Could not run',
};

/** Display only the server's check verdicts; an empty list is explicitly not assessed. */
export function MealCheckPanel({ label, value }: { label: string; value: MealChecks }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={{ flex: 1, minWidth: 130, gap: space.sm }}>
      <Txt variant="body" style={{ fontFamily: fonts.bodySemi }}>
        {label}
      </Txt>
      <Pill text={humanize(value.status).toLowerCase()} tone={value.status === 'RELEASED' ? 'ok' : 'warn'} />
      {Object.entries(checkLabels).map(([key, name]) => {
        const check = value.checks.find((item) => item.check === key);
        return (
          <Pill
            key={key}
            text={`${name}: ${check ? (checkResults[check.result] ?? check.result) : 'Not assessed'}`}
            tone={
              check?.result === 'PASSED'
                ? 'ok'
                : check?.result === 'FAILED' || check?.result === 'UNRESOLVED'
                  ? 'warn'
                  : 'neutral'
            }
          />
        );
      })}
      {value.checks.length > 0 ? (
        <Button title={open ? 'Hide details' : 'Check details'} kind="quiet" onPress={() => setOpen(!open)} />
      ) : null}
      {open
        ? value.checks.map((c, i) => (
            <View key={`${c.check}-${i}`} style={{ gap: space.xs }}>
              <Txt variant="caption">
                {checkLabels[c.check] ?? humanize(c.check)} · {checkResults[c.result] ?? c.result}
              </Txt>
              <Txt variant="bodySmall">{c.detail}</Txt>
              {c.rule_id ? <Txt variant="caption">Rule {c.rule_id}</Txt> : null}
            </View>
          ))
        : null}
    </View>
  );
}

function AnimatedBar({ ratio, color }: { ratio: number; color: string }) {
  const progress = useSharedValue(0);
  const reduced = useReducedMotion();
  useEffect(() => {
    progress.value = reduced ? ratio : withTiming(ratio, { duration: 250 });
  }, [ratio, reduced, progress]);
  const style = useAnimatedStyle(() => ({ width: `${progress.value * 100}%` as `${number}%` }));
  return <Animated.View style={[{ height: 9, borderRadius: 5, backgroundColor: color }, style]} />;
}

function NutrientPair({ nutrient: n, emphasize }: { nutrient: Nutrient; emphasize: 'base' | 'alternative' }) {
  const { low, high, source, kind } = n.reference;
  const max = Math.max(1, n.with_base ?? 0, n.with_alternative ?? 0, low ?? 0, high ?? 0);
  const pct = (v: number) => `${Math.min(100, Math.max(0, (v / max) * 100))}%` as `${number}%`;
  const refText =
    low === null && high === null
      ? 'Reference unknown'
      : low === null
        ? `Reference: up to ${display(high, n.unit)}`
        : high === null
          ? `Reference: at least ${display(low, n.unit)}`
          : `Reference: ${display(low)}–${display(high, n.unit)}`;
  const sides =
    emphasize === 'base'
      ? [
          { label: 'A · Base', value: n.with_base, status: n.status_base, color: currentColor },
          { label: 'B · Alternative', value: n.with_alternative, status: n.status_alternative, color: changeColor },
        ]
      : [
          { label: 'B · Alternative', value: n.with_alternative, status: n.status_alternative, color: changeColor },
          { label: 'A · Base', value: n.with_base, status: n.status_base, color: currentColor },
        ];
  return (
    <View style={{ gap: space.sm, paddingVertical: space.sm, borderBottomWidth: 1, borderColor: colors.border }}>
      <Txt variant="body" style={{ fontFamily: fonts.bodySemi, textTransform: 'capitalize' }}>
        {humanize(n.key)}
      </Txt>
      <Txt variant="caption">Recorded without this comparison: {display(n.today_without, n.unit)}</Txt>
      {sides.map((side) => (
        <View key={side.label} style={{ gap: space.xs }}>
          <View style={{ flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', gap: space.xs }}>
            <Txt variant="bodySmall">{side.label}</Txt>
            <Txt variant="bodySmall" style={{ color: colors.ink }}>
              {display(side.value, n.unit)} · {side.status}
            </Txt>
          </View>
          {side.value !== null && Number.isFinite(side.value) ? (
            <View
              accessible
              accessibilityLabel={`${side.label}, ${display(side.value, n.unit)}, ${side.status}. ${refText}`}
              style={{
                height: 15,
                justifyContent: 'center',
                borderRadius: 8,
                backgroundColor: colors.bg,
                overflow: 'hidden',
              }}>
              {low !== null || high !== null ? (
                <View
                  style={{
                    position: 'absolute',
                    left: pct(low ?? 0),
                    width: pct(Math.max(0, (high ?? max) - (low ?? 0))),
                    height: 15,
                    backgroundColor: colors.surfaceAlt,
                  }}
                />
              ) : null}
              <AnimatedBar ratio={Math.max(0, Math.min(1, side.value / max))} color={side.color} />
            </View>
          ) : null}
        </View>
      ))}
      <Txt variant="caption">
        {refText}
        {kind ? ` · ${kind}` : ''}
      </Txt>
      {source ? <Txt variant="caption">{source}</Txt> : null}
    </View>
  );
}

export function DayResults({ data }: { data: DayEffect }) {
  const [emphasis, setEmphasis] = useState<'base' | 'alternative'>('base');
  return (
    <Card testID="day-results">
      <Txt variant="heading">Today’s totals</Txt>
      <Txt variant="bodySmall">
        Compare both scenarios against the references returned by the model. Missing values remain unknown.
      </Txt>
      <Button
        kind="secondary"
        title={emphasis === 'base' ? 'Focus alternative first' : 'Focus base first'}
        onPress={() => setEmphasis(emphasis === 'base' ? 'alternative' : 'base')}
      />
      {data.nutrients.length === 0 ? <Txt variant="bodySmall">No nutrients returned.</Txt> : null}
      {data.nutrients.map((n) => (
        <NutrientPair key={n.key} nutrient={n} emphasize={emphasis} />
      ))}
    </Card>
  );
}

export function validTrajectory(data: WeightEffect) {
  if (data.days.length < 2 || data.days.some((d, i) => !Number.isFinite(d) || (i > 0 && d <= data.days[i - 1])))
    return false;
  return [data.current, data.change].every(
    (t) =>
      [t.mean, t.low, t.high].every((a) => a.length === data.days.length && a.every(Number.isFinite)) &&
      t.mean.every((v, i) => t.low[i] <= v && v <= t.high[i]),
  );
}

function dateValue(date: unknown): string | null {
  return typeof date === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(date) && Number.isFinite(Date.parse(date))
    ? date
    : null;
}
function originDate(inputs: Record<string, unknown>) {
  const request = inputs.request;
  return (
    dateValue(inputs.date) ??
    (request && typeof request === 'object' && 'date' in request ? dateValue(request.date) : null)
  );
}

export function WeightResults({ data, inputs }: { data: WeightEffect; inputs: Record<string, unknown> }) {
  if (!validTrajectory(data))
    return (
      <Card>
        <Notice tone="warn">The returned trajectory is incomplete. No chart can be drawn.</Notice>
      </Card>
    );
  const width = 320,
    height = 205,
    margin = { left: 43, right: 13, top: 14, bottom: 32 };
  const last = data.days[data.days.length - 1];
  const first = data.days[0];
  const origin = originDate(inputs);
  const observations = data.observations.flatMap((o) => {
    if (!origin || !dateValue(o.date) || !Number.isFinite(o.kg)) return [];
    const day = (Date.parse(o.date) - Date.parse(origin)) / 86400000;
    return day >= first && day <= last ? [{ ...o, day }] : [];
  });
  const all = [
    ...data.current.low,
    ...data.current.high,
    ...data.change.low,
    ...data.change.high,
    ...observations.map((o) => o.kg),
  ];
  const min = Math.min(...all),
    max = Math.max(...all),
    pad = Math.max(0.5, (max - min) * 0.08);
  const lo = min - pad,
    hi = max + pad;
  const x = (d: number) => margin.left + ((d - first) / (last - first)) * (width - margin.left - margin.right);
  const y = (n: number) => margin.top + ((hi - n) / (hi - lo)) * (height - margin.top - margin.bottom);
  const line = (a: number[]) => a.map((v, i) => `${i ? 'L' : 'M'}${x(data.days[i])},${y(v)}`).join(' ');
  const band = (t: Trajectory) =>
    line(t.high) +
    ' ' +
    t.low
      .map((_, i) => {
        const j = t.low.length - 1 - i;
        return `L${x(data.days[j])},${y(t.low[j])}`;
      })
      .join(' ') +
    ' Z';
  const mid = (lo + hi) / 2;
  const at = data.at_weeks[String(last / 7)];
  const summary = `Day ${last}: current estimate ${display(at?.current ?? data.current.mean.at(-1), 'kg')}, range ${display(data.current.low.at(-1))}–${display(data.current.high.at(-1), 'kg')}. Alternative estimate ${display(at?.change ?? data.change.mean.at(-1), 'kg')}, range ${display(data.change.low.at(-1))}–${display(data.change.high.at(-1), 'kg')}.`;
  return (
    <Card testID="weight-results">
      <Txt variant="heading">Trajectory comparison</Txt>
      <Txt variant="bodySmall">
        If this pattern continues, the model estimates a range. Individual responses may differ.
      </Txt>
      <View style={{ gap: space.xs }}>
        <Txt variant="caption" style={{ color: currentColor }}>
          ━ Current pattern
        </Txt>
        <Txt variant="caption" style={{ color: changeColor }}>
          ┄ Alternative pattern
        </Txt>
        <Txt variant="caption">Shaded regions: uncertainty bands · ● recorded observation</Txt>
      </View>
      <Svg width="100%" height={height} viewBox={`0 0 ${width} ${height}`} accessibilityLabel={summary}>
        {[lo, mid, hi].map((v) => (
          <Line key={v} x1={margin.left} x2={width - margin.right} y1={y(v)} y2={y(v)} stroke={colors.border} />
        ))}
        {[lo, mid, hi].map((v) => (
          <SvgText key={v} x={margin.left - 5} y={y(v) + 4} textAnchor="end" fontSize={11} fill={colors.inkSoft}>
            {v.toFixed(1)}
          </SvgText>
        ))}
        <SvgText x={margin.left} y={10} fontSize={11} fill={colors.inkSoft}>
          kg
        </SvgText>
        <Path d={band(data.current)} fill={currentColor} fillOpacity={0.1} />
        <Path d={band(data.change)} fill={changeColor} fillOpacity={0.18} />
        <Path d={line(data.current.mean)} stroke={currentColor} strokeWidth={2} fill="none" />
        <Path d={line(data.change.mean)} stroke={changeColor} strokeWidth={2.5} strokeDasharray="5 4" fill="none" />
        {observations.map((o, i) => (
          <Circle key={`${o.date}-${i}`} cx={x(o.day)} cy={y(o.kg)} r={3} fill={colors.ink} stroke={colors.surface} />
        ))}
        <SvgText x={margin.left} y={height - 10} fontSize={11} fill={colors.inkSoft}>
          Day {first}
        </SvgText>
        <SvgText x={width - margin.right} y={height - 10} textAnchor="end" fontSize={11} fill={colors.inkSoft}>
          Week {last / 7}
        </SvgText>
      </Svg>
      <Txt variant="bodySmall" testID="trajectory-summary">
        {summary}
      </Txt>
      {Object.entries(data.at_weeks).map(([w, v]) => (
        <Txt key={w} variant="caption">
          Week {w}: current {display(v.current, 'kg')} · alternative {display(v.change, 'kg')}
        </Txt>
      ))}
      <Txt variant="caption">Mean absolute error: {display(data.mae_kg, 'kg')}</Txt>
      {data.observations.length ? (
        data.observations.map((o, i) => (
          <Txt key={`${o.date}-${i}`} variant="caption">
            Recorded {o.date}: {display(o.kg, 'kg')}
          </Txt>
        ))
      ) : (
        <Txt variant="caption">No observations returned.</Txt>
      )}
      {data.observations.length > 0 && !origin ? (
        <Txt variant="caption">
          Observation dates are listed but cannot be aligned to the chart without a model start date.
        </Txt>
      ) : null}
    </Card>
  );
}

function GLCard({ data, label }: { data: GlycemicMeal; label: string }) {
  const ordered = ['low', 'medium', 'high'];
  return (
    <View style={{ gap: space.sm }}>
      <Txt variant="body" style={{ fontFamily: fonts.bodySemi }}>
        {label}
      </Txt>
      <Txt variant="number">{display(data.gl)}</Txt>
      <Pill text={data.gl === null ? 'Unknown' : `Category: ${data.category}`} />
      <View
        style={{ flexDirection: 'row', gap: space.xs }}
        accessible
        accessibilityLabel={`Glycemic load category ${data.gl === null ? 'unknown' : data.category}`}>
        {ordered.map((category) => (
          <View
            key={category}
            style={{
              flex: 1,
              paddingVertical: space.sm,
              borderRadius: radius.button,
              borderWidth: 1,
              borderColor: colors.border,
              backgroundColor: data.gl !== null && data.category === category ? colors.surfaceAlt : colors.bg,
            }}>
            <Txt variant="caption" style={{ textAlign: 'center', color: colors.ink }}>
              {category === data.category && data.gl !== null ? '● ' : ''}
              {category}
            </Txt>
          </View>
        ))}
      </View>
      {data.foods.map((f, i) => (
        <View key={`${f.name}-${i}`} style={{ borderTopWidth: 1, borderColor: colors.border, paddingTop: space.sm }}>
          <Txt variant="bodySmall">{f.name}</Txt>
          <Txt variant="caption">
            GI: {display(f.gi)} · Available carbohydrate: {display(f.available_carb_g, 'g')} · GL: {display(f.gl)}
          </Txt>
          <Txt variant="caption">{f.source_row ?? 'Source row unknown'}</Txt>
        </View>
      ))}
    </View>
  );
}

function ModelDetails({ run }: { run: Run }) {
  const [open, setOpen] = useState(false);
  return (
    <Card>
      <Txt variant="heading">Model and evidence</Txt>
      <Txt variant="body">
        {run.model.name} · v{run.model.version}
      </Txt>
      <Txt variant="caption">
        Twin version {run.twin_version} · {run.model.population}
      </Txt>
      <Pressable
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        accessibilityLabel={open ? 'Hide model assumptions' : 'Show model assumptions'}
        testID="assumptions"
        onPress={() => setOpen(!open)}
        style={{ minHeight: 44, justifyContent: 'center' }}>
        <Txt variant="bodySmall" style={{ color: changeColor, fontFamily: fonts.bodySemi }}>
          {open ? 'Hide assumptions and sources −' : 'View assumptions and sources +'}
        </Txt>
      </Pressable>
      {open ? (
        <View style={{ gap: space.sm }}>
          <Txt variant="bodySmall">Model ID: {run.model.id}</Txt>
          <Txt variant="body">Assumptions and uncertainty</Txt>
          {run.assumptions.length ? (
            run.assumptions.map((a, i) => (
              <Txt key={i} variant="bodySmall">
                • {a}
              </Txt>
            ))
          ) : (
            <Txt variant="caption">No assumptions returned.</Txt>
          )}
          <Txt variant="body">Unknowns</Txt>
          {run.unknowns.length ? (
            run.unknowns.map((a, i) => (
              <Txt key={i} variant="bodySmall">
                • {a}
              </Txt>
            ))
          ) : (
            <Txt variant="caption">No unknowns reported.</Txt>
          )}
          <Txt variant="body">References</Txt>
          {run.model.references.length ? (
            run.model.references.map((r, i) =>
              /^https?:\/\//i.test(r.url) ? (
                <SourceLink key={i} label={r.label} url={r.url} />
              ) : (
                <Txt key={i} variant="caption">
                  {r.label}
                </Txt>
              ),
            )
          ) : (
            <Txt variant="caption">No references returned.</Txt>
          )}
          <Txt variant="body">Inputs used</Txt>
          <Txt variant="caption" selectable>
            {JSON.stringify(run.inputs, null, 2)}
          </Txt>
        </View>
      ) : null}
    </Card>
  );
}

const statusText: Record<Run['status'], string> = {
  queued: 'Queued',
  running: 'Calculating…',
  done: 'Comparison complete',
  blocked: 'Comparison blocked',
  not_applicable: 'Model not applicable',
  error: 'Simulation could not finish',
};

export function RunResults({ run, stale = false }: { run: Run; stale?: boolean }) {
  const visible = canShowOutputs(run);
  return (
    <>
      <Card testID={`run-${run.status}`}>
        <Txt variant="heading">{statusText[run.status]}</Txt>
        {isMock(run) ? (
          <Notice tone="warn">
            Development fixture only. These are synthetic example outputs, not personal calculations or assessed meal
            checks.
          </Notice>
        ) : null}
        {stale ? (
          <Notice tone="warn">
            This result uses an earlier twin version. Run a new comparison for current context.
          </Notice>
        ) : null}
        {run.status_reason ? <Txt variant="bodySmall">{run.status_reason}</Txt> : null}
        <Txt variant="caption">Based on twin version {run.twin_version}</Txt>
        <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.md }}>
          <MealCheckPanel label="A · Base" value={run.safety.base} />
          <MealCheckPanel label="B · Alternative" value={run.safety.alternative} />
        </View>
        {!visible && run.status === 'done' ? (
          <Notice tone="warn">Results are not displayed: the checks or model output are incomplete.</Notice>
        ) : null}
      </Card>
      {visible && run.outputs && run.kind === 'day_effect' && 'nutrients' in run.outputs ? (
        <DayResults data={run.outputs} />
      ) : null}
      {visible && run.outputs && run.kind === 'weight_trajectory' && 'days' in run.outputs ? (
        <WeightResults data={run.outputs} inputs={run.inputs} />
      ) : null}
      {visible && run.outputs && run.kind === 'glycemic_load' && 'base' in run.outputs ? (
        <Card testID="glycemic-results">
          <Txt variant="heading">Glycemic load</Txt>
          <Txt variant="bodySmall">
            Population estimate from glycemic index tables; your response may differ. This is not a personal
            blood-glucose prediction.
          </Txt>
          <GLCard label="A · Base" data={run.outputs.base} />
          <GLCard label="B · Alternative" data={run.outputs.alternative} />
        </Card>
      ) : null}
      <ModelDetails run={run} />
    </>
  );
}
