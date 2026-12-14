import { useState } from 'react';
import { Alert, StyleSheet, Text, View } from 'react-native';
import { router } from 'expo-router';
import { useAuth } from '../../auth/AuthProvider';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage, PrimaryButton, QuietButton } from '../../ui/brand';

export default function CustomerProfile() {
  const { session, refreshProfile, signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const el = session?.user.language === 'el';
  const refresh = async () => {
    setBusy(true); setError('');
    try { await refreshProfile(); }
    catch { setError(el ? 'Δεν ήταν δυνατή η ανανέωση. Δοκιμάστε ξανά.' : 'Could not refresh your profile. Please retry.'); }
    finally { setBusy(false); }
  };
  const logout = () => Alert.alert(el ? 'Αποσύνδεση' : 'Sign out',
    el ? 'Αποσύνδεση από αυτή τη συσκευή;' : 'Sign out from this device?', [
      { text: el ? 'Ακύρωση' : 'Cancel', style: 'cancel' },
      { text: el ? 'Αποσύνδεση' : 'Sign out', style: 'destructive', onPress: () => {
        void signOut().catch(() => setError(el ? 'Η αποσύνδεση απέτυχε. Δοκιμάστε ξανά.' : 'Sign-out failed. Please retry.'));
      } },
    ]);
  return <AppScreen>
    <BrandHeader eyebrow={el ? 'ΤΟ ΠΡΟΦΙΛ ΜΟΥ' : 'MY PROFILE'} />
    <View style={styles.avatar}><Text style={styles.initial}>{(session?.user.name || 'R').trim().slice(0, 1).toUpperCase()}</Text></View>
    <Text style={styles.name}>{session?.user.name}</Text>
    <Card>
      <Text style={styles.label}>{el ? 'Διεύθυνση email' : 'Email address'}</Text>
      <Text selectable style={styles.value}>{session?.user.email}</Text>
      <Text style={[styles.label, styles.spaced]}>{el ? 'Τύπος λογαριασμού' : 'Account role'}</Text>
      <Text style={styles.value}>{session?.user.roles.join(', ').replaceAll('_', ' ')}</Text>
    </Card>
    {error ? <ErrorMessage>{error}</ErrorMessage> : null}
    <PrimaryButton label={el ? 'Ανανέωση προφίλ' : 'Refresh profile'} busy={busy} onPress={() => void refresh()} />
    <QuietButton label={el ? 'Ρυθμίσεις' : 'Settings'} onPress={() => router.navigate('/settings')} />
    <QuietButton label={el ? 'Αποσύνδεση' : 'Sign out'} onPress={logout} />
  </AppScreen>;
}
const styles = StyleSheet.create({
  avatar: { width: 68, height: 68, borderRadius: 24, backgroundColor: colors.accent, alignItems: 'center', justifyContent: 'center', marginBottom: 16 },
  initial: { color: colors.accentInk, fontWeight: '900', fontSize: 30 },
  name: { color: colors.paper, fontWeight: '800', fontSize: 27, marginBottom: 22 },
  label: { color: colors.muted, fontSize: 12, marginBottom: 7 },
  value: { color: colors.paper, fontSize: 16 },
  spaced: { marginTop: 18 },
});
