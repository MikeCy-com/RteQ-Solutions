import { useEffect, useState } from 'react';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Switch, Text, View } from 'react-native';

import {
  getMobileNotificationPreferences,
  listMobileNotifications,
  markMobileNotificationRead,
  updateMobileNotificationPreferences,
  type MobileNotificationPreferences,
  type MobilePortalNotification,
} from '../../auth/api';
import { useAuth } from '../../auth/AuthProvider';
import { text, type Locale } from '../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage, PrimaryButton } from '../../ui/brand';

const notificationKindKeys: Record<MobilePortalNotification['kind'], 'notificationOrderUpdate' | 'notificationOrderQuestion' | 'notificationShipmentUpdate' | 'notificationSupportReply' | 'notificationLicenseExpiry'> = {
  file_order_status: 'notificationOrderUpdate',
  file_order_question: 'notificationOrderQuestion',
  shop_shipment_update: 'notificationShipmentUpdate',
  support_ticket_reply: 'notificationSupportReply',
  license_expiry: 'notificationLicenseExpiry',
};

export default function NotificationsScreen() {
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [rows, setRows] = useState<MobilePortalNotification[]>([]);
  const [preferences, setPreferences] = useState<MobileNotificationPreferences>({ in_app: true, email: false });
  const [emailAvailable, setEmailAvailable] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [savingPreference, setSavingPreference] = useState<keyof MobileNotificationPreferences | null>(null);
  const [markingId, setMarkingId] = useState('');
  const [error, setError] = useState('');

  const load = async (refresh = false) => {
    if (!accessToken) return;
    if (refresh) setRefreshing(true);
    else setLoading(true);
    setError('');
    try {
      const [notices, delivery] = await Promise.all([
        listMobileNotifications(accessToken),
        getMobileNotificationPreferences(accessToken),
      ]);
      setRows(notices);
      setPreferences(delivery.notification_preferences);
      setEmailAvailable(delivery.email_delivery_available);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    let active = true;
    if (!accessToken) return () => { active = false; };
    void Promise.all([listMobileNotifications(accessToken), getMobileNotificationPreferences(accessToken)])
      .then(([notices, delivery]) => {
        if (!active) return;
        setRows(notices);
        setPreferences(delivery.notification_preferences);
        setEmailAvailable(delivery.email_delivery_available);
        setError('');
      })
      .catch(failure => { if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline')); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accessToken, locale]);

  const updatePreference = async (key: keyof MobileNotificationPreferences, value: boolean) => {
    if (!accessToken || savingPreference || (key === 'email' && value && !emailAvailable)) return;
    setSavingPreference(key);
    setError('');
    try {
      const result = await updateMobileNotificationPreferences(accessToken, { [key]: value });
      setPreferences(result.notification_preferences);
      if (key === 'in_app' && !value) setRows([]);
      else if (key === 'in_app' && value) setRows(await listMobileNotifications(accessToken));
    } catch {
      setError(text(locale, 'notificationSaveFailed'));
    } finally {
      setSavingPreference(null);
    }
  };

  const markRead = async (row: MobilePortalNotification) => {
    if (!accessToken || row.read || markingId) return;
    setMarkingId(row.id);
    setError('');
    try {
      await markMobileNotificationRead(accessToken, row.id);
      setRows(current => current.map(item => item.id === row.id ? { ...item, read: true } : item));
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setMarkingId('');
    }
  };

  const unread = rows.filter(row => !row.read).length;

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'notifications')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Text style={styles.title}>{text(locale, 'notifications')}</Text>
      <Text style={styles.subtitle}>{text(locale, 'notificationsIntro')}</Text>
      {error ? <ErrorMessage>{error}</ErrorMessage> : null}

      <View style={styles.sectionHeader}><Text style={styles.sectionTitle}>{text(locale, 'notificationPreferences')}</Text></View>
      <Card style={styles.preferencesCard}>
        <PreferenceSwitch
          label={text(locale, 'inAppNotifications')}
          value={preferences.in_app}
          disabled={!!savingPreference}
          busy={savingPreference === 'in_app'}
          onValueChange={value => void updatePreference('in_app', value)}
        />
        <View style={styles.preferenceDivider} />
        <PreferenceSwitch
          label={text(locale, 'emailNotifications')}
          value={preferences.email}
          disabled={!!savingPreference || !emailAvailable}
          busy={savingPreference === 'email'}
          onValueChange={value => void updatePreference('email', value)}
        />
        {!emailAvailable ? <Text style={styles.availability}>{text(locale, 'emailDeliveryUnavailable')}</Text> : null}
      </Card>

      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>{text(locale, 'notifications')}</Text>
        {unread ? <View style={styles.countPill}><Text style={styles.countText}>{unread}</Text></View> : null}
      </View>
      {loading ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loading && rows.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'noNotifications')}</Text></Card> : null}
      <View style={styles.noticeList}>
        {rows.map(row => {
          const details = [
            row.customer_message,
            row.subject,
            row.shipment_status ? `${row.carrier ? `${row.carrier} · ` : ''}${row.shipment_status.replaceAll('_', ' ')}${row.tracking_number ? ` · ${row.tracking_number}` : ''}` : '',
            row.days_remaining !== undefined ? `${row.days_remaining} ${locale === 'el' ? 'ημέρες' : 'days'} · ${row.expires_at ? new Date(row.expires_at).toLocaleDateString(locale === 'el' ? 'el-CY' : 'en-GB') : ''}` : '',
            row.to_status ? row.to_status.replaceAll('_', ' ') : '',
          ].filter(Boolean);
          const title = row.order_no || row.ticket_no || row.title || text(locale, notificationKindKeys[row.kind]);
          const card = (
            <Card style={[styles.noticeCard, !row.read && styles.unreadCard]}>
              <View style={styles.noticeTop}>
                <Text style={styles.noticeKind}>{text(locale, notificationKindKeys[row.kind])}</Text>
                <Text style={[styles.readState, !row.read && styles.unreadText]}>{text(locale, row.read ? 'notificationRead' : 'notificationUnread')}</Text>
              </View>
              <Text style={styles.noticeTitle}>{title}</Text>
              {details.map((detail, index) => <Text key={`${row.id}-detail-${index}`} style={styles.noticeDetail}>{detail}</Text>)}
              <Text style={styles.date}>{new Date(row.created_at).toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB')}</Text>
              {row.order_id && row.kind !== 'shop_shipment_update' ? <Link href={{ pathname: '/files/[orderId]', params: { orderId: row.order_id } }} asChild>
                <Pressable accessibilityRole="button" style={styles.openButton}><Text style={styles.openText}>{text(locale, 'notificationOpenOrder')}</Text></Pressable>
              </Link> : null}
              {row.ticket_id ? <Link href={{ pathname: '/support/[ticketId]', params: { ticketId: row.ticket_id } }} asChild>
                <Pressable accessibilityRole="button" style={styles.openButton}><Text style={styles.openText}>{text(locale, 'notificationOpenSupport')}</Text></Pressable>
              </Link> : null}
              {!row.read ? <Pressable accessibilityRole="button" disabled={!!markingId} onPress={() => void markRead(row)} style={styles.markButton}>
                <Text style={styles.markText}>{markingId === row.id ? '…' : text(locale, 'markNotificationRead')}</Text>
              </Pressable> : null}
            </Card>
          );
          return <View key={row.id}>{card}</View>;
        })}
      </View>
      <View style={styles.refreshButton}>
        <PrimaryButton busy={refreshing} label={text(locale, 'refreshNotifications')} onPress={() => void load(true)} />
      </View>
    </AppScreen>
  );
}

function PreferenceSwitch({
  label, value, disabled, busy, onValueChange,
}: { label: string; value: boolean; disabled: boolean; busy: boolean; onValueChange: (value: boolean) => void }) {
  return (
    <View style={styles.preferenceRow}>
      <Text style={[styles.preferenceLabel, disabled && styles.disabledLabel]}>{busy ? '… ' : ''}{label}</Text>
      <Switch
        value={value}
        disabled={disabled}
        onValueChange={onValueChange}
        trackColor={{ false: colors.line, true: '#66763F' }}
        thumbColor={value ? colors.accent : colors.muted}
      />
    </View>
  );
}

const styles = StyleSheet.create({
  title: { color: colors.paper, fontSize: 25, fontWeight: '800', marginTop: 6 },
  subtitle: { color: colors.muted, fontSize: 13, lineHeight: 20, marginTop: 7, marginBottom: 4 },
  sectionHeader: { flexDirection: 'row', alignItems: 'center', gap: 8, marginTop: 23, marginBottom: 10 },
  sectionTitle: { color: colors.paper, fontSize: 15, fontWeight: '800' },
  preferencesCard: { paddingVertical: 8, paddingHorizontal: 16 },
  preferenceRow: { minHeight: 55, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 12 },
  preferenceLabel: { color: colors.paper, fontSize: 13, fontWeight: '600', flex: 1 },
  disabledLabel: { color: colors.muted },
  preferenceDivider: { height: 1, backgroundColor: colors.line },
  availability: { color: colors.muted, fontSize: 11, lineHeight: 16, paddingBottom: 10 },
  countPill: { minWidth: 22, height: 22, alignItems: 'center', justifyContent: 'center', borderRadius: 12, backgroundColor: colors.accent },
  countText: { color: colors.accentInk, fontSize: 11, fontWeight: '900' },
  noticeList: { gap: 9 },
  noticeCard: { padding: 15 },
  unreadCard: { borderColor: '#72854A' },
  noticeTop: { flexDirection: 'row', justifyContent: 'space-between', gap: 8 },
  noticeKind: { color: colors.accent, fontSize: 10, fontWeight: '800', letterSpacing: 0.5, flexShrink: 1 },
  readState: { color: colors.muted, fontSize: 9, fontWeight: '700' },
  unreadText: { color: colors.accent },
  noticeTitle: { color: colors.paper, fontSize: 15, fontWeight: '700', marginTop: 10 },
  noticeDetail: { color: colors.muted, fontSize: 12, lineHeight: 18, marginTop: 5 },
  date: { color: colors.muted, fontSize: 10, marginTop: 10 },
  markButton: { alignSelf: 'flex-start', paddingVertical: 9, paddingRight: 12 },
  markText: { color: colors.accent, fontSize: 11, fontWeight: '700' },
  openButton: { alignSelf: 'flex-start', paddingVertical: 8, paddingRight: 12 },
  openText: { color: colors.paper, fontSize: 11, fontWeight: '700' },
  refreshButton: { marginTop: 17 },
  muted: { color: colors.muted, fontSize: 13, lineHeight: 20 },
});
