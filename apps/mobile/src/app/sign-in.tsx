import { Link } from 'expo-router';
import { useState } from 'react';
import { Pressable } from 'react-native';

import { Button, Field, FormError, Notice } from '@/components/form';
import { Screen, Txt } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { colors, minTouch } from '@/theme/tokens';

export default function SignInScreen() {
  const { signIn, accountDeleted } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await signIn(email.trim(), password);
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not sign in.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen title="Sign in" subtitle="Your twin keeps your health context so meal checks use what is true for you.">
      {accountDeleted ? (
        <Notice>
          <Txt variant="bodySmall" testID="account-deleted">
            Your account and everything recorded in it have been deleted.
          </Txt>
        </Notice>
      ) : null}
      <Field
        testID="email"
        label="Email"
        autoCapitalize="none"
        autoComplete="email"
        keyboardType="email-address"
        value={email}
        onChangeText={setEmail}
      />
      <Field
        testID="password"
        label="Password"
        secureTextEntry
        autoComplete="current-password"
        value={password}
        onChangeText={setPassword}
        onSubmitEditing={submit}
      />
      <FormError message={error} />
      <Button testID="sign-in" title="Sign in" onPress={submit} busy={busy} disabled={!email || !password} />
      <Link href="/sign-up" asChild>
        <Pressable accessibilityRole="link" style={{ minHeight: minTouch, justifyContent: 'center' }}>
          <Txt variant="body" style={{ color: colors.twin }}>
            New here? Create an account
          </Txt>
        </Pressable>
      </Link>
      <Link href="/legal/privacy" asChild>
        <Pressable accessibilityRole="link" style={{ minHeight: minTouch, justifyContent: 'center' }}>
          <Txt variant="bodySmall">Privacy</Txt>
        </Pressable>
      </Link>
      <Link href="/connection" asChild>
        <Pressable accessibilityRole="link" style={{ minHeight: minTouch, justifyContent: 'center' }}>
          <Txt variant="bodySmall">Connection status</Txt>
        </Pressable>
      </Link>
    </Screen>
  );
}
