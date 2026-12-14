import { Redirect, Stack } from 'expo-router';
import { useAuth } from '../../auth/AuthProvider';
import { AppScreen } from '../../ui/brand';
import CustomerChrome from '../../ui/CustomerChrome';

export default function CustomerLayout() {
  const { isLoading, session } = useAuth();
  if (isLoading) return <AppScreen scroll={false} />;
  if (!session) return <Redirect href="/sign-in" />;
  // Retain existing routes and detail stacks, including notification deep links.
  return <CustomerChrome><Stack screenOptions={{ headerShown: false }} /></CustomerChrome>;
}
