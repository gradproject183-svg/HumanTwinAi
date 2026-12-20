import type { Profile } from '@humantwin/api-client';
import { useRouter } from 'expo-router';

import { Button, Row } from '@/components/form';
import { goalLabel } from '@/components/profile';
import { Card, Screen, Txt } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { useMedications, useProfile } from '@/lib/queries';

function summary(p: Profile | undefined) {
  if (!p) return {} as Record<string, string>;
  const declared = (d: string, n: number, none: string) =>
    d === 'unknown' ? 'Unknown: not answered yet' : d === 'none' ? none : `${n} listed`;
  const about = [
    p.date_of_birth ? `born ${p.date_of_birth}` : null,
    p.height_cm != null ? `${p.height_cm} cm` : null,
    p.weight ? `${p.weight.value_kg} kg` : null,
  ].filter(Boolean);
  const unchecked = p.allergies.filter((a) => !a.checkable).length;
  return {
    about: about.length ? about.join(' · ') : 'Unknown: not given yet',
    allergies:
      declared(p.allergies_declared, p.allergies.length, 'None') +
      (unchecked ? ` · ${unchecked} cannot be checked` : ''),
    conditions: declared(p.conditions_declared, p.conditions.length, 'None'),
    goals: p.goals.length ? p.goals.map((g) => goalLabel(g.goal_type)).join(', ') : 'No goal yet',
    preferences: `${(p.preferences.dietary_rule ?? []).length} rules · ${(p.preferences.like ?? []).length} likes`,
    labs: p.labs.length ? `${p.labs.length} results` : 'None entered',
    twin: p.twin.current_version ? `Version ${p.twin.current_version}` : 'No version yet',
  };
}

export default function MeScreen() {
  const router = useRouter();
  const { user, signOut } = useAuth();
  const profile = useProfile();
  const meds = useMedications();
  const s = summary(profile.data);
  const unresolved = meds.data?.filter((m) => m.interaction_check === 'UNRESOLVED').length ?? 0;

  return (
    <Screen title="Me" subtitle={user ? `${user.name} · ${user.email}` : undefined}>
      <Card>
        <Row testID="row-about" title="About you" detail={s.about} onPress={() => router.push('/profile/about')} />
        <Row
          testID="row-allergies"
          title="Allergies"
          detail={s.allergies}
          onPress={() => router.push('/profile/allergies')}
        />
        <Row title="Health conditions" detail={s.conditions} onPress={() => router.push('/profile/conditions')} />
        <Row
          testID="row-meds"
          title="Medicines"
          detail={
            meds.data ? `${meds.data.length} recorded${unresolved ? ` · ${unresolved} unresolved` : ''}` : undefined
          }
          onPress={() => router.push('/medications')}
        />
        <Row title="Goals" detail={s.goals} onPress={() => router.push('/profile/goals')} />
        <Row
          title="Food preferences and rules"
          detail={s.preferences}
          onPress={() => router.push('/profile/preferences')}
        />
        <Row title="Lab results" detail={s.labs} onPress={() => router.push('/profile/labs')} />
      </Card>
      <Card>
        <Row testID="row-health" title="Phone health data" onPress={() => router.push('/phone-health')} />
        <Row testID="row-progress" title="Progress" onPress={() => router.push('/progress')} />
        <Row testID="row-twin" title="Twin history" detail={s.twin} onPress={() => router.push('/twin/history')} />
        <Row
          testID="row-privacy"
          title="Privacy and your data"
          detail="What is stored, and how to delete it"
          onPress={() => router.push('/legal/privacy')}
        />
        <Row title="Connection status" onPress={() => router.push('/connection')} />
      </Card>
      {profile.error ? <Txt variant="bodySmall">{profile.error.message}</Txt> : null}
      <Button testID="sign-out" title="Sign out" kind="quiet" onPress={signOut} />
    </Screen>
  );
}
