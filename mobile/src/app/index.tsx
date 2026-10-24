import { Redirect } from 'expo-router';

import { useAuth } from '../auth/AuthProvider';
import { AppScreen } from '../ui/brand';

export default function IndexRoute() {
  const { isLoading, session } = useAuth();
  if (isLoading) return <AppScreen scroll={false} />;
  return <Redirect href={session ? '/home' : '/sign-in'} />;
}
