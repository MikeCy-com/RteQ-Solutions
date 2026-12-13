import { useMemo, useState } from 'react';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import { Link } from 'expo-router';

import { MobileApiError } from '../../auth/api';
import { useAuth } from '../../auth/AuthProvider';
import { text, type Locale } from '../../i18n/strings';
import {
  AppScreen,
  BrandHeader,
  Card,
  colors,
  ErrorMessage,
  PrimaryButton,
  QuietButton,
} from '../../ui/brand';

export default function HomeScreen() {
  const { session, signOut, refreshProfile } = useAuth();
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const roleLabel = useMemo(() => {
    if (session?.user.roles.includes('dealer')) return text(locale, 'dealer');
    return text(locale, 'customer');
  }, [locale, session?.user.roles]);

  const refresh = async () => {
    setRefreshing(true);
    setError('');
    try {
      await refreshProfile();
    } catch (failure) {
      if (failure instanceof MobileApiError && failure.code === 'NETWORK_ERROR') {
        setError(text(locale, 'offline'));
      } else if (failure instanceof Error) {
        setError(failure.message);
      }
    } finally {
      setRefreshing(false);
    }
  };

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'homeEyebrow')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <View style={styles.headingRow}>
        <View style={styles.avatar}>
          <Text style={styles.avatarText}>{(session?.user.name || 'R').trim().slice(0, 1).toUpperCase()}</Text>
        </View>
        <View style={styles.titleWrap}>
          <Text style={styles.welcome}>{text(locale, 'welcome')}</Text>
          <Text style={styles.name}>{session?.user.name ?? 'RTEQ'}</Text>
        </View>
      </View>

      {error ? <ErrorMessage>{error}</ErrorMessage> : null}

      <Card style={styles.accountCard}>
        <View style={styles.rolePill}><Text style={styles.roleText}>{roleLabel.toUpperCase()}</Text></View>
        <Text style={styles.label}>{text(locale, 'signedInAs')}</Text>
        <Text style={styles.email}>{session?.user.email}</Text>
        <View style={styles.cardDivider} />
        <Text style={styles.label}>{text(locale, 'expires')}</Text>
        <Text style={styles.value}>{session ? new Date(session.expires_at).toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB') : '—'}</Text>
      </Card>

      <View style={styles.actionStack}>
        <Link href="/assistant" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'assistant')}</Text>
              <Text style={styles.securityHint}>{text(locale, 'assistantIntro')}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/wallet" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'wallet')}</Text>
              <Text style={styles.securityHint}>{text(locale, 'walletIntro')}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/invoices" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'invoices')}</Text>
              <Text style={styles.securityHint}>{text(locale, 'invoicesIntro')}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/vehicles" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'vehicles')}</Text>
              <Text style={styles.securityHint}>{text(locale, 'vehiclesIntro')}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/shop" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{locale === 'el' ? 'Το κατάστημά μου' : 'My Shop'}</Text>
              <Text style={styles.securityHint}>{locale === 'el' ? 'Παραγγελίες και αποστολές' : 'Orders and shipment updates'}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/notifications" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'notifications')}</Text>
              <Text style={styles.securityHint}>{text(locale, 'notificationsIntro')}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/files" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'fileServices')}</Text>
              <Text style={styles.securityHint}>{text(locale, 'fileServicesIntro')}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/support" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'support')}</Text>
              <Text style={styles.securityHint}>{text(locale, 'supportIntro')}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <Link href="/security" asChild>
          <Pressable accessibilityRole="button" style={styles.securityButton}>
            <View>
              <Text style={styles.securityTitle}>{text(locale, 'security')}</Text>
              <Text style={styles.securityHint}>{locale === 'el' ? 'Διαχείριση πρόσβασης εφαρμογής' : 'Manage mobile access'}</Text>
            </View>
            <Text style={styles.arrow}>›</Text>
          </Pressable>
        </Link>
        <PrimaryButton
          busy={refreshing}
          label={refreshing ? text(locale, 'refreshing') : text(locale, 'refresh')}
          onPress={() => void refresh()}
        />
        <QuietButton
          label={text(locale, 'signOut')}
          onPress={() => Alert.alert(
            text(locale, 'signOut'),
            locale === 'el' ? 'Θέλετε να αποσυνδεθείτε από αυτή τη συσκευή;' : 'Sign out from this device?',
            [
              { text: text(locale, 'cancel'), style: 'cancel' },
              { text: text(locale, 'signOut'), style: 'destructive', onPress: () => { void signOut(); } },
            ],
          )}
        />
      </View>

      <View style={styles.footerRule} />
      <Text style={styles.footer}>PRIVATE CUSTOMER ACCESS</Text>
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  headingRow: { flexDirection: 'row', alignItems: 'center', gap: 14, marginTop: 10, marginBottom: 24 },
  avatar: { width: 54, height: 54, borderRadius: 18, backgroundColor: colors.accent, alignItems: 'center', justifyContent: 'center' },
  avatarText: { color: colors.accentInk, fontWeight: '900', fontSize: 21 },
  titleWrap: { flex: 1 },
  welcome: { color: colors.muted, fontSize: 13 },
  name: { color: colors.paper, fontSize: 24, fontWeight: '800', marginTop: 2 },
  accountCard: { padding: 21 },
  rolePill: { alignSelf: 'flex-start', paddingHorizontal: 10, paddingVertical: 6, borderRadius: 20, backgroundColor: '#2B3A2D', marginBottom: 22 },
  roleText: { color: colors.accent, fontSize: 9, fontWeight: '800', letterSpacing: 1.2 },
  label: { color: colors.muted, fontSize: 12, marginBottom: 6 },
  email: { color: colors.paper, fontSize: 16, fontWeight: '600' },
  cardDivider: { height: 1, backgroundColor: colors.line, marginVertical: 18 },
  value: { color: colors.paper, fontSize: 14, fontWeight: '600' },
  actionStack: { gap: 9, marginTop: 18 },
  securityButton: { minHeight: 73, paddingHorizontal: 16, paddingVertical: 12, borderRadius: 16, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.panel, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between' },
  securityTitle: { color: colors.paper, fontSize: 14, fontWeight: '700' },
  securityHint: { color: colors.muted, fontSize: 11, marginTop: 4 },
  arrow: { color: colors.accent, fontSize: 27, paddingHorizontal: 5 },
  footerRule: { height: 1, backgroundColor: '#26332C', marginTop: 35, marginBottom: 15 },
  footer: { color: '#758279', fontSize: 9, fontWeight: '700', letterSpacing: 1.8, textAlign: 'center' },
});

