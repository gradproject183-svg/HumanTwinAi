/** FR03: mandatory dietary rules are kept apart from likes and dislikes. Rules block a meal; the rest only rank. */
import type { Profile } from '@humantwin/api-client';
import { useState } from 'react';

import { Button, ChipInput, FormError, Notice, SavedNote } from '@/components/form';
import { Conflicts } from '@/components/profile';
import { Card, Page, Txt } from '@/components/ui';
import { useProfile, useSaveProfile } from '@/lib/queries';

type Prefs = { dietary_rule: string[]; like: string[]; dislike: string[]; cuisine: string[]; availability: string[] };

const from = (p: Profile): Prefs => {
  const pick = (k: keyof Prefs) => (p.preferences[k] ?? []).map((x) => x.value);
  return {
    dietary_rule: pick('dietary_rule'),
    like: pick('like'),
    dislike: pick('dislike'),
    cuisine: pick('cuisine'),
    availability: pick('availability'),
  };
};

export default function PreferencesScreen() {
  const profile = useProfile();
  return profile.data ? <PreferencesEditor saved={profile.data} /> : <Page intro="Loading…" />;
}

function PreferencesEditor({ saved }: { saved: Profile }) {
  const save = useSaveProfile();
  const [prefs, setPrefs] = useState<Prefs>(() => from(saved));
  const [version, setVersion] = useState<number | null | undefined>(undefined);
  const set = (k: keyof Prefs) => (items: string[]) => {
    setPrefs({ ...prefs, [k]: items });
    setVersion(undefined);
  };

  return (
    <Page>
      <Conflicts profile={saved} />
      <Card>
        <Txt variant="heading">Dietary rules</Txt>
        <Notice>A rule always applies: a meal that breaks it is never suggested.</Notice>
        <ChipInput
          label="Rules"
          placeholder="e.g. halal, vegetarian"
          items={prefs.dietary_rule}
          onChange={set('dietary_rule')}
        />
      </Card>
      <Card>
        <Txt variant="heading">Preferences</Txt>
        <Txt variant="caption">These only change the order of suitable meals.</Txt>
        <ChipInput label="Foods I like" placeholder="e.g. pasta" items={prefs.like} onChange={set('like')} />
        <ChipInput label="Foods I don't like" placeholder="e.g. okra" items={prefs.dislike} onChange={set('dislike')} />
        <ChipInput
          label="Cuisines"
          placeholder="e.g. Italian, Mexican"
          items={prefs.cuisine}
          onChange={set('cuisine')}
        />
        <ChipInput
          label="Foods I can get easily"
          placeholder="e.g. lentils"
          items={prefs.availability}
          onChange={set('availability')}
        />
      </Card>
      <FormError message={save.error?.message} />
      <Button
        testID="save"
        title="Save preferences"
        busy={save.isPending}
        onPress={async () => {
          const saved = await save.mutateAsync({ preferences: prefs }).catch(() => null);
          if (saved) setVersion(saved.twin_version);
        }}
      />
      <SavedNote version={version} />
    </Page>
  );
}
