/** Share with a dietitian: their code, who it is, then which parts. Nothing is chosen in advance. */
import type { DietitianName, ShareScope } from '@humantwin/api-client';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable, StyleSheet, View } from 'react-native';

import { Button, Field, FormError, Notice } from '@/components/form';
import { Card, Page, Txt } from '@/components/ui';
import { useIdempotencyKey } from '@/lib/queries';
import { SCOPES, lookupDietitian, useShare } from '@/lib/sharing';
import { colors, minTouch, radius, space } from '@/theme/tokens';

export default function AddShareScreen() {
  const router = useRouter();
  const share = useShare();
  const { key, renew } = useIdempotencyKey();
  const [code, setCode] = useState('');
  const [found, setFound] = useState<DietitianName | null>(null);
  const [looking, setLooking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [scopes, setScopes] = useState<ShareScope[]>([]);

  const look = async () => {
    setLooking(true);
    setError(null);
    try {
      setFound(await lookupDietitian(code));
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The code could not be checked. Try again.');
    } finally {
      setLooking(false);
    }
  };
  const toggle = (s: ShareScope) => {
    setScopes(scopes.includes(s) ? scopes.filter((x) => x !== s) : [...scopes, s]);
    renew(); // a different choice is a different request
  };
  const save = () =>
    share.mutate({ body: { share_code: code, scopes }, key }, { onSuccess: () => router.replace('/sharing') });

  if (!found)
    return (
      <Page intro="Ask your dietitian for their share code. They find it in the HumanTwin AI portal.">
        <Card>
          <Field
            testID="code"
            label="Share code"
            placeholder="ABCD-2345"
            value={code}
            onChangeText={setCode}
            autoCapitalize="characters"
            autoCorrect={false}
            maxLength={20}
          />
          <FormError message={error} />
          <Button testID="look" title="Find" busy={looking} disabled={code.trim().length < 8} onPress={look} />
        </Card>
      </Page>
    );

  return (
    <Page>
      <Card testID="found">
        <Txt variant="caption">This code belongs to</Txt>
        <Txt variant="heading">{found.name}</Txt>
        <Txt variant="bodySmall">Licence number given: {found.license_number ?? 'none'}</Txt>
        <Notice tone="warn">HumanTwin has not verified this licence. Share only if you know this person.</Notice>
        <Button
          kind="quiet"
          title="Not the right person"
          onPress={() => {
            setFound(null);
            setScopes([]);
            renew();
          }}
        />
      </Card>
      <Card>
        <Txt variant="heading">What can they see?</Txt>
        {SCOPES.map((s) => {
          const on = scopes.includes(s.value);
          return (
            <Pressable
              key={s.value}
              testID={`scope-${s.value}`}
              accessibilityRole="checkbox"
              accessibilityState={{ checked: on }}
              accessibilityLabel={`${s.label}. ${s.detail}`}
              onPress={() => toggle(s.value)}
              style={[styles.option, on && styles.on]}>
              <View style={[styles.box, on && styles.boxOn]}>
                {on ? (
                  <Txt variant="caption" style={{ color: colors.surface }}>
                    ✓
                  </Txt>
                ) : null}
              </View>
              <View style={{ flex: 1 }}>
                <Txt variant="body">{s.label}</Txt>
                <Txt variant="caption">{s.detail}</Txt>
              </View>
            </Pressable>
          );
        })}
        {scopes.includes('recommendations') && !scopes.includes('profile') ? (
          <Notice>
            The dietitian will see whether each check passed, but not your allergies or conditions behind it.
          </Notice>
        ) : null}
        <Txt variant="caption">They can read these parts, not change them. You can stop at any time.</Txt>
        <FormError message={share.error?.message} />
        <Button testID="share" title="Share" disabled={!scopes.length} busy={share.isPending} onPress={save} />
      </Card>
    </Page>
  );
}

const styles = StyleSheet.create({
  option: {
    minHeight: minTouch,
    flexDirection: 'row',
    gap: space.md,
    alignItems: 'center',
    padding: space.sm,
    borderRadius: radius.button,
    borderWidth: 1.5,
    borderColor: colors.border,
  },
  on: { borderColor: colors.twin, backgroundColor: colors.surfaceAlt },
  box: {
    width: 24,
    height: 24,
    borderRadius: 6,
    borderWidth: 1.5,
    borderColor: colors.inkSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  boxOn: { backgroundColor: colors.twin, borderColor: colors.twin },
});
