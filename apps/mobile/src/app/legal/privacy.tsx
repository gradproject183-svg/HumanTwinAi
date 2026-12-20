import { useRouter } from 'expo-router';

import { Button, FormError } from '@/components/form';
import { Card, Page, Txt } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { privacySections } from '@/lib/privacy';
import { usePrivacy } from '@/lib/queries';

/** The privacy notice; open to people who have not signed up yet. */
export default function PrivacyScreen() {
  const router = useRouter();
  const { status } = useAuth();
  const privacy = usePrivacy();
  return (
    <Page intro="What the app stores about you, why, and how to delete it.">
      {privacy.data ? (
        <>
          {privacySections(privacy.data).map((s) => (
            <Card key={s.title}>
              <Txt variant="heading">{s.title}</Txt>
              {s.lines.map((line) => (
                <Txt key={line} variant="bodySmall">
                  {line}
                </Txt>
              ))}
            </Card>
          ))}
          <Txt variant="caption">Updated {privacy.data.updated}</Txt>
        </>
      ) : privacy.error ? (
        <FormError message={privacy.error.message} />
      ) : (
        <Txt variant="bodySmall">Loading…</Txt>
      )}
      {status === 'signedIn' ? (
        <Button
          testID="open-delete-account"
          title="Delete my account"
          kind="secondary"
          // replace, not push: after deletion no signed-in or privacy page is left open under the sign-in screen
          onPress={() => router.replace('/delete-account')}
        />
      ) : null}
    </Page>
  );
}
