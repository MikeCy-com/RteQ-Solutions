import { useCallback, useEffect, useState } from 'react';
import { Alert, Pressable, StyleSheet, Text, View } from 'react-native';
import { router } from 'expo-router';

import { listSessions, listTrustedDevices, revokeSession, revokeTrustedDevice, type MobileDeviceSession, type TrustedDevice } from '../../auth/api';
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

export default function SecurityScreen() {
  const { session, clearTrustedDevice } = useAuth();
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [sessions, setSessions] = useState<MobileDeviceSession[]>([]);
  const [trusted, setTrusted] = useState<TrustedDevice[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyId, setBusyId] = useState('');
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    if (!session) throw new Error(text(locale, 'offline'));
    return Promise.all([
      listSessions(session.access_token),
      listTrustedDevices(session.access_token),
    ]);
  }, [locale, session]);

  useEffect(() => {
    let active = true;
    void load()
      .then(([activeSessions, rememberedDevices]) => {
        if (!active) return;
        setSessions(activeSessions);
        setTrusted(rememberedDevices);
        setError('');
      })
      .catch(failure => {
        if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => { active = false; };
  }, [load, locale]);

  const refresh = async () => {
    setLoading(true);
    setError('');
    try {
      const [activeSessions, rememberedDevices] = await load();
      setSessions(activeSessions);
      setTrusted(rememberedDevices);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setLoading(false);
    }
  };

  const doRevokeSession = async (entry: MobileDeviceSession) => {
    if (!session || entry.current) return;
    setBusyId(entry.id);
    try {
      await revokeSession(session.access_token, entry.id);
      setSessions(rows => rows.filter(row => row.id !== entry.id));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setBusyId('');
    }
  };

  const confirmSessionRevoke = (entry: MobileDeviceSession) => {
    Alert.alert(
      text(locale, 'revoke'),
      locale === 'el' ? 'Η συνεδρία αυτής της συσκευής θα τερματιστεί.' : 'This device session will lose access.',
      [
        { text: text(locale, 'cancel'), style: 'cancel' },
        { text: text(locale, 'revoke'), style: 'destructive', onPress: () => { void doRevokeSession(entry); } },
      ],
    );
  };

  const doRevokeTrusted = async (entry: TrustedDevice) => {
    if (!session) return;
    setBusyId(entry.id);
    try {
      await revokeTrustedDevice(session.access_token, entry.id);
      if (entry.current) await clearTrustedDevice();
      setTrusted(rows => rows.filter(row => row.id !== entry.id));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setBusyId('');
    }
  };

  const confirmTrustedRevoke = (entry: TrustedDevice) => {
    Alert.alert(
      text(locale, 'revoke'),
      locale === 'el' ? 'Αυτή η συσκευή θα ζητήσει ξανά επαλήθευση κατά τη σύνδεση.' : 'This device will need MFA again at its next sign in.',
      [
        { text: text(locale, 'cancel'), style: 'cancel' },
        { text: text(locale, 'revoke'), style: 'destructive', onPress: () => { void doRevokeTrusted(entry); } },
      ],
    );
  };

  const formatDate = (value?: string) => value
    ? new Date(value).toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB', { dateStyle: 'medium', timeStyle: 'short' })
    : '—';

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'homeEyebrow')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Pressable accessibilityRole="button" onPress={() => router.back()} style={styles.backButton}>
        <Text style={styles.backText}>‹  {locale === 'el' ? 'Λογαριασμός' : 'Account'}</Text>
      </Pressable>
      <Text style={styles.title}>{text(locale, 'security')}</Text>
      <Text style={styles.description}>{text(locale, 'securityIntro')}</Text>
      {error ? <ErrorMessage>{error}</ErrorMessage> : null}

      <SectionTitle title={text(locale, 'activeSessions')} />
      {loading ? (
        <Text style={styles.empty}>{locale === 'el' ? 'Φόρτωση…' : 'Loading…'}</Text>
      ) : sessions.length ? sessions.map(entry => (
        <Card key={entry.id} style={styles.deviceCard}>
          <View style={styles.deviceHeading}>
            <Text style={styles.deviceName}>RTEQ Portal</Text>
            {entry.current ? <View style={styles.currentPill}><Text style={styles.currentText}>{text(locale, 'current')}</Text></View> : null}
          </View>
          <Text style={styles.meta}>Last activity · {formatDate(entry.last_active ?? entry.created_at)}</Text>
          <Text style={styles.meta}>Expires · {formatDate(entry.expires_at)}</Text>
          {entry.current ? (
            <Text style={styles.keepCurrent}>{text(locale, 'revokeCurrent')}</Text>
          ) : (
            <ActionLink busy={busyId === entry.id} label={text(locale, 'revoke')} onPress={() => confirmSessionRevoke(entry)} />
          )}
        </Card>
      )) : <Text style={styles.empty}>{text(locale, 'noSessions')}</Text>}

      <SectionTitle title={text(locale, 'trustedDevices')} />
      {!loading && trusted.length ? trusted.map(entry => (
        <Card key={entry.id} style={styles.deviceCard}>
          <View style={styles.deviceHeading}>
            <Text style={styles.deviceName}>{entry.created_from_user_agent || 'Remembered device'}</Text>
            {entry.current ? <View style={styles.currentPill}><Text style={styles.currentText}>{text(locale, 'current')}</Text></View> : null}
          </View>
          <Text style={styles.meta}>{locale === 'el' ? 'Τελευταία χρήση' : 'Last used'} · {formatDate(entry.last_used_at)}</Text>
          <Text style={styles.meta}>{locale === 'el' ? 'Λήγει' : 'Expires'} · {formatDate(entry.expires_at)}</Text>
          <ActionLink busy={busyId === entry.id} label={text(locale, 'revoke')} onPress={() => confirmTrustedRevoke(entry)} />
        </Card>
      )) : null}
      {!loading && !trusted.length ? <Text style={styles.empty}>{text(locale, 'noTrustedDevices')}</Text> : null}

      <PrimaryButton
        busy={loading}
        label={loading ? text(locale, 'refreshing') : text(locale, 'refresh')}
        onPress={() => void refresh()}
      />
      <QuietButton label={locale === 'el' ? 'Πίσω στον λογαριασμό' : 'Back to account'} onPress={() => router.back()} />
    </AppScreen>
  );
}

function SectionTitle({ title }: { title: string }) {
  return <Text style={styles.sectionTitle}>{title}</Text>;
}

function ActionLink({ busy, label, onPress }: { busy: boolean; label: string; onPress: () => void }) {
  return (
    <Pressable accessibilityRole="button" disabled={busy} onPress={onPress} style={styles.actionLink}>
      <Text style={styles.actionText}>{busy ? '…' : label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  backButton: { alignSelf: 'flex-start', paddingVertical: 4, marginTop: -9, marginBottom: 12 },
  backText: { color: colors.accent, fontSize: 13, fontWeight: '700' },
  title: { color: colors.paper, fontSize: 27, lineHeight: 34, fontWeight: '800', letterSpacing: -0.4 },
  description: { color: colors.muted, fontSize: 13, lineHeight: 20, marginTop: 9, marginBottom: 13 },
  sectionTitle: { color: colors.paper, fontSize: 14, fontWeight: '700', marginTop: 22, marginBottom: 10 },
  deviceCard: { padding: 16, marginBottom: 9 },
  deviceHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 9 },
  deviceName: { color: colors.paper, fontWeight: '700', fontSize: 13, flex: 1 },
  currentPill: { paddingHorizontal: 8, paddingVertical: 4, borderRadius: 15, backgroundColor: '#2B3A2D' },
  currentText: { color: colors.accent, fontSize: 9, fontWeight: '700' },
  meta: { color: colors.muted, fontSize: 11, marginBottom: 5 },
  actionLink: { alignSelf: 'flex-start', marginTop: 5, paddingVertical: 8, paddingRight: 12 },
  actionText: { color: colors.danger, fontSize: 12, fontWeight: '700' },
  keepCurrent: { color: colors.muted, fontSize: 11, marginTop: 8 },
  empty: { color: colors.muted, fontSize: 12, lineHeight: 19, marginBottom: 7 },
});
