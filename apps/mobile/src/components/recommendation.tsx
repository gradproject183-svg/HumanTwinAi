/**
 * The recommendation card and its states (INC-04, UI05). A check chip opens its text, rule and sources.
 * There is no overall verdict on the screen: only which checks passed, on which twin version.
 */
import type { Recommendation, RecommendationCheck } from '@humantwin/api-client';
import { ChevronDown, ChevronUp } from 'lucide-react-native';
import { useState, type ReactNode } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { Notice, Pill } from '@/components/form';
import { SourceLink, TotalsSummary } from '@/components/meal';
import { Card, Txt } from '@/components/ui';
import { CHECK_LABEL, OUTCOME_LABEL, RESULT_LABEL, describeReference, resultTone } from '@/lib/recommend';
import { colors, fonts, minTouch, radius, space } from '@/theme/tokens';

export function CheckChips({ checks }: { checks: RecommendationCheck[] }) {
  const [open, setOpen] = useState<string | null>(null);
  const shown = checks.find((c) => c.check_type === open);
  return (
    <View style={{ gap: space.sm }} testID="checks">
      <View style={styles.chips}>
        {checks.map((c) => {
          const tone = resultTone(c.result);
          const selected = open === c.check_type;
          return (
            <Pressable
              key={c.check_type}
              testID={`check-${c.check_type}`}
              accessibilityRole="button"
              accessibilityState={{ expanded: selected }}
              accessibilityLabel={`${CHECK_LABEL[c.check_type]}: ${RESULT_LABEL[c.result]}`}
              onPress={() => setOpen(selected ? null : c.check_type)}
              style={[
                styles.chip,
                {
                  backgroundColor: tone === 'ok' ? colors.surfaceAlt : tone === 'warn' ? colors.safetySoft : colors.bg,
                },
                selected && styles.chipOpen,
              ]}>
              <Txt variant="caption" style={{ color: colors.ink, fontFamily: fonts.bodySemi }}>
                {CHECK_LABEL[c.check_type]}
              </Txt>
              <Txt variant="caption">{RESULT_LABEL[c.result]}</Txt>
            </Pressable>
          );
        })}
      </View>
      {shown ? (
        <View style={styles.detail} testID="check-detail">
          <Txt variant="bodySmall" style={{ color: colors.ink }}>
            {shown.text}
          </Txt>
          {shown.rule ? (
            <Txt variant="caption">
              Rule {shown.rule}: {shown.rule_text}
            </Txt>
          ) : null}
          {shown.sources.map((s) => (
            <SourceLink key={s.name + s.url} url={s.url} label={s.name} />
          ))}
        </View>
      ) : (
        <Txt variant="caption">Tap a check to see its reason and source.</Txt>
      )}
    </View>
  );
}

export function Section({ title, children, testID }: { title: string; children: ReactNode; testID?: string }) {
  const [open, setOpen] = useState(false);
  const Icon = open ? ChevronUp : ChevronDown;
  return (
    <View>
      <Pressable
        testID={testID}
        accessibilityRole="button"
        accessibilityState={{ expanded: open }}
        onPress={() => setOpen(!open)}
        style={styles.sectionHead}>
        <Txt variant="bodySmall" style={{ color: colors.ink, fontFamily: fonts.bodySemi, flex: 1 }}>
          {title}
        </Txt>
        <Icon color={colors.inkSoft} size={20} />
      </Pressable>
      {open ? <View style={{ gap: space.sm }}>{children}</View> : null}
    </View>
  );
}

export function Considered({ rec }: { rec: Recommendation }) {
  if (!rec.considered.length) return null;
  return (
    <Section title={`Meals not suggested (${rec.considered.length})`} testID="considered">
      {rec.considered.map((c) => (
        <View key={c.meal} style={{ gap: space.xs }}>
          <View style={styles.row}>
            <Txt variant="bodySmall" style={{ color: colors.ink, flex: 1 }}>
              {c.meal}
            </Txt>
            <Pill text={OUTCOME_LABEL[c.outcome]} tone={c.outcome === 'RANKED_OUT' ? 'neutral' : 'warn'} />
          </View>
          <Txt variant="caption">{c.reason}</Txt>
        </View>
      ))}
    </Section>
  );
}

export function RecommendationCard({ rec, actions }: { rec: Recommendation; actions?: ReactNode }) {
  if (!rec.meal) return null;
  const { meal } = rec;
  return (
    <Card testID="recommendation">
      <Txt variant="heading">{meal.name}</Txt>
      {meal.name_ar ? <Txt variant="bodySmall">{meal.name_ar}</Txt> : null}
      <TotalsSummary totals={meal.totals} testID="recommendation-totals" />
      <View>
        {meal.items.map((i) => (
          <View key={i.name} style={styles.row}>
            <Txt variant="bodySmall" style={{ color: colors.ink, flex: 1 }}>
              {i.name}
            </Txt>
            <Txt variant="bodySmall">{i.grams} g</Txt>
          </View>
        ))}
      </View>

      <Txt variant="caption" testID="twin-version">
        Checked on version {rec.twin_version} of your twin
      </Txt>
      <CheckChips checks={rec.checks} />

      {rec.timing.map((t) => (
        <Notice key={t.medication}>
          <Txt variant="bodySmall" style={{ color: colors.ink, fontFamily: fonts.bodySemi }}>
            {t.medication}: what the label says about meals
          </Txt>
          {t.statements.map((s) => (
            <View key={s.text}>
              <Txt variant="bodySmall">“{s.text}”</Txt>
              <SourceLink url={s.source_url} label="DailyMed label" />
            </View>
          ))}
          <Txt variant="caption">This is label text, not a schedule. Keep taking your medicine as prescribed.</Txt>
        </Notice>
      ))}

      <View style={{ gap: space.sm }} testID="reasons">
        <Txt variant="bodySmall" style={{ color: colors.ink, fontFamily: fonts.bodySemi }}>
          Why this meal
        </Txt>
        {rec.reasons.map((r) => (
          <Txt key={r.text} variant="bodySmall">
            • {r.text}
          </Txt>
        ))}
      </View>
      <View style={{ gap: space.sm }} testID="limitations">
        <Txt variant="bodySmall" style={{ color: colors.ink, fontFamily: fonts.bodySemi }}>
          What to know
        </Txt>
        {rec.limitations.map((r) => (
          <Txt key={r.text} variant="bodySmall">
            • {r.text}
          </Txt>
        ))}
      </View>

      {rec.lifestyle ? (
        <Section title="Your recent records" testID="lifestyle">
          {[...rec.lifestyle.used, ...rec.lifestyle.recorded_not_used].map((r) => (
            <Txt key={r.kind} variant="bodySmall">
              {r.kind[0].toUpperCase() + r.kind.slice(1)}: {r.text} ({r.date}).{' '}
              {r.use ? `Used. ${r.use}` : 'Shown only; it did not change the choice.'}
            </Txt>
          ))}
          {rec.lifestyle.unavailable.length ? (
            <Txt variant="bodySmall">Not recorded: {rec.lifestyle.unavailable.join(', ')}.</Txt>
          ) : null}
          <Txt variant="caption">From the 7 days before the request.</Txt>
        </Section>
      ) : null}
      <Section title="Beside the daily reference values" testID="references">
        {rec.references.map((r) => (
          <Txt key={r.nutrient + r.kind} variant="bodySmall">
            {describeReference(r)}
          </Txt>
        ))}
        <Txt variant="caption">For information. One meal is not a whole day.</Txt>
      </Section>
      <Considered rec={rec} />
      <Section title={`Sources (${rec.sources.length})`} testID="sources">
        {rec.sources.map((s) => (
          <SourceLink key={s.name + s.url} url={s.url} label={s.name} />
        ))}
      </Section>
      {actions}
    </Card>
  );
}

const styles = StyleSheet.create({
  chips: { flexDirection: 'row', flexWrap: 'wrap', gap: space.sm },
  chip: {
    minHeight: minTouch,
    justifyContent: 'center',
    paddingHorizontal: space.md,
    paddingVertical: space.xs,
    borderRadius: radius.button,
    borderWidth: 1.5,
    borderColor: 'transparent',
  },
  chipOpen: { borderColor: colors.twin },
  detail: { backgroundColor: colors.bg, borderRadius: radius.button, padding: space.md, gap: space.sm },
  row: { flexDirection: 'row', alignItems: 'center', gap: space.sm, paddingVertical: space.xs },
  sectionHead: { minHeight: minTouch, flexDirection: 'row', alignItems: 'center', gap: space.sm },
});
