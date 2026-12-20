import { Inter_400Regular, Inter_500Medium, Inter_600SemiBold } from '@expo-google-fonts/inter';
import { Sora_600SemiBold, Sora_700Bold } from '@expo-google-fonts/sora';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { useFonts } from 'expo-font';
import { Stack } from 'expo-router';
import * as SplashScreen from 'expo-splash-screen';
import { StatusBar } from 'expo-status-bar';
import { useEffect, useState } from 'react';

import { AuthProvider, useAuth } from '@/lib/auth';
import { useAutoHealthSync } from '@/lib/health/sync';
import { colors, fonts } from '@/theme/tokens';

SplashScreen.preventAutoHideAsync();

export default function RootLayout() {
  const [queryClient] = useState(() => new QueryClient());
  const [loaded, error] = useFonts({
    Sora_600SemiBold,
    Sora_700Bold,
    Inter_400Regular,
    Inter_500Medium,
    Inter_600SemiBold,
  });

  useEffect(() => {
    if (loaded || error) SplashScreen.hideAsync();
  }, [loaded, error]);

  if (!loaded && !error) return null;

  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <StatusBar style="dark" />
        <Routes />
      </AuthProvider>
    </QueryClientProvider>
  );
}

/** Signed-out users see only sign-in, sign-up and the connection check; everything else needs an account. */
function Routes() {
  const { status } = useAuth();
  useAutoHealthSync();
  if (status === 'loading') return null;
  const signedIn = status === 'signedIn';
  return (
    <Stack
      screenOptions={{
        contentStyle: { backgroundColor: colors.bg },
        headerTintColor: colors.ink,
        headerTitleStyle: { fontFamily: fonts.headline },
        headerStyle: { backgroundColor: colors.bg },
        headerBackButtonDisplayMode: 'minimal',
      }}>
      <Stack.Protected guard={!signedIn}>
        <Stack.Screen name="sign-in" options={{ headerShown: false }} />
        <Stack.Screen name="sign-up" options={{ title: 'Create account' }} />
      </Stack.Protected>
      <Stack.Protected guard={signedIn}>
        <Stack.Screen name="(tabs)" options={{ headerShown: false }} />
        <Stack.Screen name="onboarding" options={{ title: 'Set up your twin', gestureEnabled: false }} />
        <Stack.Screen name="profile/about" options={{ title: 'About you' }} />
        <Stack.Screen name="profile/allergies" options={{ title: 'Allergies' }} />
        <Stack.Screen name="profile/conditions" options={{ title: 'Health conditions' }} />
        <Stack.Screen name="profile/preferences" options={{ title: 'Food preferences' }} />
        <Stack.Screen name="profile/goals" options={{ title: 'Goals' }} />
        <Stack.Screen name="profile/labs" options={{ title: 'Lab results' }} />
        <Stack.Screen name="medications/index" options={{ title: 'Medicines' }} />
        <Stack.Screen name="medications/add" options={{ title: 'Add a medicine' }} />
        <Stack.Screen name="medications/[id]" options={{ title: 'Medicine' }} />
        <Stack.Screen name="meals/add" options={{ title: 'Add a meal' }} />
        <Stack.Screen name="meals/photo" options={{ title: 'Meal from a photo' }} />
        <Stack.Screen name="meals/[id]" options={{ title: 'Meal' }} />
        <Stack.Screen name="delete-account" options={{ title: 'Delete my account' }} />
        <Stack.Screen name="records/add" options={{ title: 'Add a record' }} />
        <Stack.Screen name="records/[id]" options={{ title: 'Record' }} />
        <Stack.Screen name="phone-health" options={{ title: 'Phone health data' }} />
        <Stack.Screen name="progress" options={{ title: 'Progress' }} />
        <Stack.Screen name="twin/history" options={{ title: 'Twin history' }} />
      </Stack.Protected>
      {/* In a folder on purpose: a top-level "privacy" route became the landing page for signed-out people. */}
      <Stack.Screen name="legal/privacy" options={{ title: 'Privacy' }} />
      <Stack.Screen name="connection" options={{ title: 'Connection' }} />
    </Stack>
  );
}
