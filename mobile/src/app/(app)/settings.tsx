import { StyleSheet, Text } from 'react-native';
import { router } from 'expo-router';
import { useAuth } from '../../auth/AuthProvider';
import { AppScreen, BrandHeader, Card, colors, QuietButton } from '../../ui/brand';

export default function CustomerSettings() {
  const { session } = useAuth();
  const el = session?.user.language === 'el';
  return <AppScreen>
    <BrandHeader eyebrow={el ? 'ΡΥΘΜΙΣΕΙΣ' : 'SETTINGS'} />
    <Text style={styles.title}>{el ? 'Ο λογαριασμός σας' : 'Your account'}</Text>
    <Card>
      <QuietButton label={el ? 'Το προφίλ μου' : 'My profile'} onPress={() => router.navigate('/profile')} />
      <QuietButton label={el ? 'Ασφάλεια και συσκευές' : 'Security and devices'} onPress={() => router.navigate('/security')} />
      <QuietButton label={el ? 'Ειδοποιήσεις και push' : 'Notifications and push'} onPress={() => router.navigate('/notifications')} />
    </Card>
  </AppScreen>;
}
const styles = StyleSheet.create({ title: { color: colors.paper, fontSize: 26, fontWeight: '800', marginBottom: 22 } });
