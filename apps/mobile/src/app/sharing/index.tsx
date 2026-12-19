/** Who sees my records, and what (UC22, FR36). Stopping works on the dietitian's next request. */
import type { SharePermission } from '@humantwin/api-client';
import { useRouter } from 'expo-router';
import { useState } from 'react';
import { ActivityIndicator, View } from 'react-native';

import { Button, FormError, Notice, Pill } from '@/components/form';
import { Card, Page, Txt } from '@/components/ui';
import { scopeLabel, useShares, useStopSharing } from '@/lib/sharing';
import { colors, space } from '@/theme/tokens';

const day = (iso: string) => new Date(iso).toLocaleDateString();

function Active({ share }: { share: SharePermission }) {
  const stop = useStopSharing();
  const [asking, setAsking] = useState(false);
  return (
    <Card testID={`share-${share.permission_id}`}>
      <Txt variant="heading">{share.dietitian.name}</Txt>
      <Txt variant="caption">
        Licence number given: {share.dietitian.license_number ?? 'none'} (not verified by HumanTwin)
      </Txt>
      <View style={{ flexDirection: 'row', flexWrap: 'wrap', gap: space.sm }}>
        {share.scopes.map((s) => (
          <Pill key={s} text={scopeLabel(s)} tone="ok" />
        ))}
      </View>
      <Txt variant="caption">Shared since {day(share.granted_at)}</Txt>
      <FormError message={stop.error?.message} />
      {asking ? (
        <View style={{ gap: space.sm }}>
          <Txt variant="bodySmall">
            {share.dietitian.name} will not be able to open your records any more. Reviews already written stay with
            you.
          </Txt>
          <Button
            testID="stop-confirm"
            title="Stop sharing"
            busy={stop.isPending}
            onPress={() => stop.mutate(share.permission_id)}
          />
          <Button kind="quiet" title="Keep sharing" onPress={() => setAsking(false)} />
        </View>
      ) : (
        <Button testID="stop" kind="secondary" title="Stop sharing…" onPress={() => setAsking(true)} />
      )}
    </Card>
  );
}

export default function SharingScreen() {
  const router = useRouter();
  const shares = useShares();
  const active = shares.data?.filter((s) => s.status === 'active') ?? [];
  const ended = shares.data?.filter((s) => s.status === 'revoked') ?? [];
  return (
    <Page intro="Nobody sees your records unless you share them. You choose the parts, and you can stop at any time.">
      {shares.isLoading ? <ActivityIndicator color={colors.twin} /> : null}
      {shares.isError ? (
        <Card>
          <FormError message="Your sharing list could not be loaded." />
          <Button kind="secondary" title="Try again" onPress={() => void shares.refetch()} />
        </Card>
      ) : null}
      {shares.data && !active.length ? <Notice>You are not sharing anything now.</Notice> : null}
      {active.map((s) => (
        <Active key={s.permission_id} share={s} />
      ))}
      <Button testID="add-share" title="Share with a dietitian" onPress={() => router.push('/sharing/add')} />
      {ended.length ? (
        <Card testID="ended">
          <Txt variant="heading">Ended</Txt>
          {ended.map((s) => (
            <Txt key={s.permission_id} variant="bodySmall">
              {s.dietitian.name}: {s.scopes.map(scopeLabel).join(', ')}. {day(s.granted_at)} to{' '}
              {s.revoked_at ? day(s.revoked_at) : 'unknown'}
            </Txt>
          ))}
        </Card>
      ) : null}
    </Page>
  );
}
