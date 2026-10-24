import { Redirect, Stack } from 'expo-router';

import { useAuth } from '../../auth/AuthProvider';
import { AppScreen } from '../../ui/brand';

export default function GuestLayout() {
  const { isLoading, session } = useAuth();
  if (isLoading) return <AppScreen scroll={false} />;
  if (session) return <Redirect href="/home" />;
  return <Stack screenOptions={{ headerShown: false }} />;
}
