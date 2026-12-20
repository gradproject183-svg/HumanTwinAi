/** Profile editors shared by onboarding and the Me screens (UI01). Blank stays unknown; "none" must be chosen. */
import type { DeclaredList, GoalIn, Profile, ProfileIn } from '@humantwin/api-client';
import { View } from 'react-native';

import { ChipInput, Choice, Field, Notice, parseDate, parseNumber } from '@/components/form';
import { Txt } from '@/components/ui';
import { classifyAllergy, nearGroup } from '@/lib/allergens';
import { useAllergenGroups } from '@/lib/queries';
import { space } from '@/theme/tokens';

type Kind = 'allergies' | 'conditions';
const WORDS: Record<Kind, { unknown: string; none: string; listed: string; add: string; placeholder: string }> = {
  allergies: {
    unknown: 'Not answered yet',
    none: 'No known allergies',
    listed: 'I have allergies',
    add: 'Allergies',
    placeholder: 'e.g. sesame, peanut',
  },
  conditions: {
    unknown: 'Not answered yet',
    none: 'No health conditions',
    listed: 'I have conditions',
    add: 'Health conditions',
    placeholder: 'e.g. type 2 diabetes',
  },
};

/** unknown / none / listed. Leaving it unanswered keeps it unknown, which is not the same as none. */
export function DeclaredEditor({
  kind,
  value,
  onChange,
}: {
  kind: Kind;
  value: DeclaredList;
  onChange: (value: DeclaredList) => void;
}) {
  const words = WORDS[kind];
  const groups = useAllergenGroups();
  const describe =
    kind === 'allergies' && groups.data
      ? (item: string) => {
          const { group } = classifyAllergy(item, groups.data);
          const near = group ? null : nearGroup(item, groups.data);
          return group
            ? { text: `Checked as: ${group.name}` }
            : {
                text: near
                  ? `Cannot be checked as written. If you mean ${near.name}, type "${near.name}"`
                  : 'Cannot be checked: not one of the 9 allergen groups we cover',
                warn: true,
              };
        }
      : undefined;
  return (
    <View style={{ gap: space.md }}>
      <Choice
        options={[
          { value: 'unknown', label: words.unknown },
          { value: 'none', label: words.none },
          { value: 'listed', label: words.listed },
        ]}
        value={value.declared}
        onChange={(d) => onChange({ declared: d ?? 'unknown', items: d === 'listed' ? (value.items ?? []) : [] })}
      />
      {value.declared === 'listed' ? (
        <ChipInput
          testID={`${kind}-input`}
          label={words.add}
          placeholder={words.placeholder}
          items={value.items ?? []}
          onChange={(items) => onChange({ declared: 'listed', items })}
          describe={describe}
        />
      ) : null}
      {value.declared === 'unknown' ? (
        <Notice>
          {kind === 'allergies'
            ? 'Unknown is kept as unknown. Meals cannot pass the allergy check until you answer.'
            : 'Unknown is kept as unknown, not as "none".'}
        </Notice>
      ) : null}
      {kind === 'allergies' && groups.data ? (
        <Txt variant="caption">
          We can check these groups: {groups.data.map((g) => g.name).join(', ')}. Other allergies are saved and shown,
          but no meal can be cleared for them.
        </Txt>
      ) : null}
    </View>
  );
}

export type AboutDraft = {
  name: string;
  dob: string;
  sex: ProfileIn['sex'] | null;
  pregnancy: NonNullable<ProfileIn['pregnancy']>;
  height: string;
  weight: string;
  budget: string;
  location: string;
};

export function aboutFromProfile(p: Profile | undefined): AboutDraft {
  return {
    name: p?.name ?? '',
    dob: p?.date_of_birth ?? '',
    sex: p?.sex ?? null,
    pregnancy: p?.pregnancy ?? 'unknown',
    height: p?.height_cm != null ? String(p.height_cm) : '',
    weight: p?.weight ? String(p.weight.value_kg) : '',
    budget: p?.budget ?? '',
    location: p?.location ?? '',
  };
}

export type AboutErrors = Partial<Record<keyof AboutDraft, string>>;

/** Build the PUT body. Empty fields are sent as null (unknown); weight is only sent when given. */
export function aboutToBody(d: AboutDraft): { body: ProfileIn; errors: AboutErrors } {
  const errors: AboutErrors = {};
  const dob = parseDate(d.dob);
  if (dob === null) errors.dob = 'Use the form YYYY-MM-DD, e.g. 1998-04-12.';
  const height = parseNumber(d.height);
  if (height !== undefined && (Number.isNaN(height) || height < 50 || height > 272))
    errors.height = 'Height in cm, between 50 and 272.';
  const weight = parseNumber(d.weight);
  if (weight !== undefined && (Number.isNaN(weight) || weight < 20 || weight > 400))
    errors.weight = 'Weight in kg, between 20 and 400.';
  if (!d.name.trim()) errors.name = 'Enter your name.';
  const body: ProfileIn = {
    name: d.name.trim(),
    date_of_birth: dob ?? null,
    sex: d.sex ?? null,
    height_cm: height === undefined || Number.isNaN(height) ? null : Math.round(height * 10) / 10,
    budget: d.budget.trim() || null,
    location: d.location.trim() || null,
  };
  if (d.sex !== 'male') body.pregnancy = d.pregnancy; // not asked of men; the server keeps it unknown
  if (weight !== undefined && !Number.isNaN(weight)) body.weight_kg = Math.round(weight * 10) / 10;
  return { body, errors };
}

export function AboutForm({
  value,
  onChange,
  errors,
  showContext = true,
}: {
  value: AboutDraft;
  onChange: (value: AboutDraft) => void;
  errors: AboutErrors;
  showContext?: boolean;
}) {
  const set = (patch: Partial<AboutDraft>) => onChange({ ...value, ...patch });
  return (
    <View style={{ gap: space.md }}>
      <Field label="Name" value={value.name} onChangeText={(name) => set({ name })} error={errors.name} />
      <Field
        label="Date of birth"
        hint="YYYY-MM-DD. Leave empty if you prefer; it stays unknown."
        placeholder="1998-04-12"
        value={value.dob}
        onChangeText={(dob) => set({ dob })}
        error={errors.dob}
        keyboardType="numbers-and-punctuation"
      />
      <Choice
        label="Sex (used by the body models)"
        clearable
        options={[
          { value: 'female', label: 'Female' },
          { value: 'male', label: 'Male' },
          { value: 'other', label: 'Other' },
        ]}
        value={value.sex}
        onChange={(sex) => set({ sex })}
      />
      {value.sex === 'female' || value.sex === 'other' ? (
        <View style={{ gap: space.xs }}>
          <Choice
            label="Pregnant or breastfeeding?"
            clearable
            options={[
              { value: 'no', label: 'No' },
              { value: 'pregnant', label: 'Pregnant' },
              { value: 'breastfeeding', label: 'Breastfeeding' },
            ]}
            value={value.pregnancy === 'unknown' ? null : value.pregnancy}
            onChange={(p) => set({ pregnancy: p ?? 'unknown' })}
          />
          <Txt variant="caption">The weight model does not cover it. Left empty, it stays unknown.</Txt>
        </View>
      ) : null}
      <Field
        label="Height (cm)"
        placeholder="165"
        value={value.height}
        onChangeText={(height) => set({ height })}
        error={errors.height}
        keyboardType="decimal-pad"
      />
      <Field
        label="Weight (kg)"
        hint="Saved as a measurement for today."
        placeholder="70"
        value={value.weight}
        onChangeText={(weight) => set({ weight })}
        error={errors.weight}
        keyboardType="decimal-pad"
      />
      {showContext ? (
        <>
          <Field
            label="Budget"
            placeholder="e.g. low, medium"
            value={value.budget}
            onChangeText={(budget) => set({ budget })}
          />
          <Field
            label="Location"
            placeholder="e.g. Alexandria"
            value={value.location}
            onChangeText={(location) => set({ location })}
          />
        </>
      ) : null}
    </View>
  );
}

export const GOAL_TYPES: { value: GoalIn['goal_type']; label: string }[] = [
  { value: 'weight_loss', label: 'Lose weight' },
  { value: 'weight_maintenance', label: 'Keep my weight' },
  { value: 'weight_gain', label: 'Gain weight' },
  { value: 'glucose_control', label: 'Steadier blood sugar' },
  { value: 'general_health', label: 'Eat healthier' },
];

export const goalLabel = (t: string) => GOAL_TYPES.find((g) => g.value === t)?.label ?? t;

export type GoalDraft = { type: GoalIn['goal_type'] | null; target: string; date: string };

export function goalToBody(d: GoalDraft): { body: GoalIn | null; error: string | null } {
  if (!d.type) return { body: null, error: 'Choose a goal.' };
  const target = parseNumber(d.target);
  if (target !== undefined && (Number.isNaN(target) || target < 0))
    return { body: null, error: 'Target weight in kg.' };
  const date = parseDate(d.date);
  if (date === null) return { body: null, error: 'Target date as YYYY-MM-DD.' };
  const body: GoalIn = { goal_type: d.type };
  if (target !== undefined) {
    body.target_value = target;
    body.target_unit = 'kg';
  }
  if (date) body.target_date = date;
  return { body, error: null };
}

export function GoalForm({ value, onChange }: { value: GoalDraft; onChange: (v: GoalDraft) => void }) {
  const weightGoal =
    value.type === 'weight_loss' || value.type === 'weight_gain' || value.type === 'weight_maintenance';
  return (
    <View style={{ gap: space.md }}>
      <Choice options={GOAL_TYPES} value={value.type} onChange={(type) => onChange({ ...value, type })} />
      {weightGoal ? (
        <>
          <Field
            label="Target weight (kg), optional"
            keyboardType="decimal-pad"
            value={value.target}
            onChangeText={(target) => onChange({ ...value, target })}
          />
          <Field
            label="By date, optional"
            placeholder="2027-06-01"
            value={value.date}
            onChangeText={(date) => onChange({ ...value, date })}
          />
        </>
      ) : null}
    </View>
  );
}

/** Foods recorded both as liked and as an allergen: both are shown and the user decides (FR02, FR03). */
export function Conflicts({ profile }: { profile: Profile }) {
  if (!profile.conflicts.length) return null;
  return (
    <Notice tone="warn">
      {profile.conflicts.map((c) => (
        <Txt key={`${c.food}-${c.allergen}`} variant="bodySmall" testID="conflict">
          You like “{c.food}”, and you are allergic to “{c.allergen}”.
        </Txt>
      ))}
      <Txt variant="bodySmall">Remove the one that is wrong. Until then the allergy applies.</Txt>
    </Notice>
  );
}
