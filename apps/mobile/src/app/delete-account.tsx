import { useRouter } from 'expo-router';
import { useState } from 'react';

import { Button, Field, FormError, Notice } from '@/components/form';
import { Card, Page, Txt } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { forgetHealth } from '@/lib/health/sync';

/** Password, then one last question. After it succeeds the app returns to sign-in by itself. */
export default function DeleteAccountScreen() {
  const router = useRouter();
  const { user, deleteAccount } = useAuth();
  const [password, setPassword] = useState('');
  const [asking, setAsking] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const remove = async () => {
    setBusy(true);
    setError(null);
    try {
      await deleteAccount(password);
      if (user) await forgetHealth(user.user_id).catch(() => {});
    } catch (e) {
      setError(e instanceof Error ? e.message : 'The account could not be deleted.');
      setAsking(false);
      setBusy(false);
    }
  };

  return (
    <Page>
      <Card>
        <Txt variant="heading">This deletes everything in {user?.email ?? 'your account'}</Txt>
        <Txt variant="bodySmall">
          Your profile, allergies, conditions, medicines, lab results, goals, meals, photos, daily records, twin history
          and suggestions. It happens at once and nobody can bring it back.
        </Txt>
      </Card>
      <Field
        testID="delete-password"
        label="Your password"
        secureTextEntry
        autoComplete="current-password"
        value={password}
        onChangeText={(t) => {
          setPassword(t);
          setAsking(false);
        }}
      />
      <FormError message={error} />
      {asking ? (
        <Notice tone="warn">
          <Txt variant="bodySmall">Delete your account for good? This cannot be undone.</Txt>
          <Button testID="delete-forever" title="Yes, delete everything" busy={busy} onPress={remove} />
          {busy ? null : <Button title="Keep my account" kind="quiet" onPress={() => router.back()} />}
        </Notice>
      ) : (
        <Button
          testID="delete-continue"
          title="Continue"
          kind="secondary"
          disabled={!password}
          onPress={() => setAsking(password.length > 0)}
        />
      )}
    </Page>
  );
}
