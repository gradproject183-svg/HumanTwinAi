import { Link, useRouter } from 'expo-router';
import { useState } from 'react';
import { Pressable } from 'react-native';

import { Button, Field, FormError } from '@/components/form';
import { Screen, Txt } from '@/components/ui';
import { useAuth } from '@/lib/auth';
import { colors, minTouch } from '@/theme/tokens';

export default function SignUpScreen() {
  const { signUp } = useAuth();
  const router = useRouter();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const short = password.length > 0 && password.length < 10;

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      await signUp(name.trim(), email.trim(), password);
      router.replace('/onboarding');
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not create the account.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <Screen
      title="Create your account"
      subtitle="Then set up your twin. It takes a few minutes and you can skip any step.">
      <Field testID="name" label="Name" autoComplete="name" value={name} onChangeText={setName} />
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
        hint="At least 10 characters."
        error={short ? 'At least 10 characters.' : null}
        secureTextEntry
        autoComplete="new-password"
        value={password}
        onChangeText={setPassword}
      />
      <Link href="/legal/privacy" asChild>
        <Pressable
          testID="privacy-link"
          accessibilityRole="link"
          style={{ minHeight: minTouch, justifyContent: 'center' }}>
          <Txt variant="bodySmall" style={{ color: colors.twin }}>
            Before you start: what the app stores about you, and how to delete it
          </Txt>
        </Pressable>
      </Link>
      <FormError message={error} />
      <Button
        testID="sign-up"
        title="Create account"
        onPress={submit}
        busy={busy}
        disabled={!name.trim() || !email.trim() || password.length < 10}
      />
    </Screen>
  );
}
