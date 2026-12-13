import { useEffect, useState } from 'react';
import * as SecureStore from 'expo-secure-store';
import Constants from 'expo-constants';
import * as Notifications from 'expo-notifications';
import { AndroidImportance } from 'expo-notifications';
import { Link, useLocalSearchParams } from 'expo-router';
import { Platform, Pressable, StyleSheet, Switch, Text, View } from 'react-native';

import {
  getMobileNotificationPreferences,
  listMobileNotifications,
  markMobileNotificationRead,
  newMobileRequestKey,
  registerMobilePushDevice,
  removeMobilePushDevice,
  updateMobileNotificationPreferences,
  type MobileNotificationPreferences,
  type MobilePortalNotification,
} from '../../auth/api';
import { useAuth } from '../../auth/AuthProvider';
import { text, type Locale } from '../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage, PrimaryButton } from '../../ui/brand';

const PUSH_INSTALLATION_KEY = 'rteq.portal.mobile.push-installation.v1';

function easProjectId() {
  return process.env.EXPO_PUBLIC_EAS_PROJECT_ID?.trim()
    || Constants.expoConfig?.extra?.eas?.projectId
    || '';
}

async function installationId() {
  const existing = await SecureStore.getItemAsync(PUSH_INSTALLATION_KEY);
  if (existing) return existing;
  const created = `rteq-${newMobileRequestKey()}`;
  await SecureStore.setItemAsync(PUSH_INSTALLATION_KEY, created);
  return created;
}

async function expoPushToken(requestPermission: boolean) {
  if (Platform.OS === 'android') {
    await Notifications.setNotificationChannelAsync('rteq-updates', {
      name: 'RTEQ account updates',
      importance: AndroidImportance.DEFAULT,
      vibrationPattern: [0, 250, 250, 250],
      lightColor: '#D8752D',
    });
  }
  let permission = await Notifications.getPermissionsAsync();
  if (permission.status !== 'granted' && requestPermission) {
    permission = await Notifications.requestPermissionsAsync();
  }
  const projectId = easProjectId();
  if (permission.status !== 'granted' || !projectId) return '';
  return (await Notifications.getExpoPushTokenAsync({ projectId })).data;
}

const notificationKindKeys: Record<MobilePortalNotification['kind'], 'notificationOrderUpdate' | 'notificationOrderQuestion' | 'notificationShipmentUpdate' | 'notificationSupportReply' | 'notificationLicenseExpiry' | 'notificationAbandonedCart'> = {
  file_order_status: 'notificationOrderUpdate',
  file_order_question: 'notificationOrderQuestion',
  shop_shipment_update: 'notificationShipmentUpdate',
  support_ticket_reply: 'notificationSupportReply',
  license_expiry: 'notificationLicenseExpiry',
  abandoned_cart: 'notificationAbandonedCart',
};

export default function NotificationsScreen() {
  const { session } = useAuth();
  const { noticeId } = useLocalSearchParams<{ noticeId?: string }>();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [rows, setRows] = useState<MobilePortalNotification[]>([]);
  const [preferences, setPreferences] = useState<MobileNotificationPreferences>({ in_app: true, email: false, push: false });
  const [emailAvailable, setEmailAvailable] = useState(false);
  const [pushAvailable, setPushAvailable] = useState(false);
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
      setRows(orderNoticeFirst(notices, noticeId));
      setPreferences(delivery.notification_preferences);
      setEmailAvailable(delivery.email_delivery_available);
      setPushAvailable(delivery.push_delivery_available && !!easProjectId() && Platform.OS !== 'web');
      if (delivery.notification_preferences.push && delivery.push_delivery_available && easProjectId() && Platform.OS !== 'web') {
        try {
          const token = await expoPushToken(false);
          if (token) await registerMobilePushDevice(accessToken, { token, installation_id: await installationId(), platform: Platform.OS as 'android' | 'ios' });
        } catch {
          // Keep reading existing notifications if the OS push service is temporarily unavailable.
        }
      }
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
      .then(async ([notices, delivery]) => {
        if (!active) return;
        setRows(orderNoticeFirst(notices, noticeId));
        setPreferences(delivery.notification_preferences);
        setEmailAvailable(delivery.email_delivery_available);
        setPushAvailable(delivery.push_delivery_available && !!easProjectId() && Platform.OS !== 'web');
        if (delivery.notification_preferences.push && delivery.push_delivery_available && easProjectId() && Platform.OS !== 'web') {
          try {
            const permission = await Notifications.getPermissionsAsync();
            if (permission.status === 'granted') {
              const token = await expoPushToken(false);
              if (token) await registerMobilePushDevice(accessToken, { token, installation_id: await installationId(), platform: Platform.OS as 'android' | 'ios' });
            }
          } catch {
            // Push refresh is optional; keep the in-app notification list available.
          }
        }
        setError('');
      })
      .catch(failure => { if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline')); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accessToken, locale, noticeId]);

  const updatePreference = async (key: keyof MobileNotificationPreferences, value: boolean) => {
    if (!accessToken || savingPreference || key === 'push' || (key === 'email' && value && !emailAvailable)) return;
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

  const updatePushPreference = async (enabled: boolean) => {
    if (!accessToken || savingPreference || !pushAvailable || (enabled && !preferences.in_app)) return;
    setSavingPreference('push');
    setError('');
    try {
      if (enabled) {
        const token = await expoPushToken(true);
        if (!token) throw new Error(text(locale, 'pushDeliveryUnavailable'));
        const result = await updateMobileNotificationPreferences(accessToken, { push: true });
        try {
          await registerMobilePushDevice(accessToken, {
            token,
            installation_id: await installationId(),
            platform: Platform.OS as 'android' | 'ios',
          });
        } catch (failure) {
          await updateMobileNotificationPreferences(accessToken, { push: false }).catch(() => undefined);
          throw failure;
        }
        setPreferences(result.notification_preferences);
      } else {
        const result = await updateMobileNotificationPreferences(accessToken, { push: false });
        setPreferences(result.notification_preferences);
        const id = await SecureStore.getItemAsync(PUSH_INSTALLATION_KEY);
        if (id) await removeMobilePushDevice(accessToken, id);
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'notificationSaveFailed'));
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
        <View style={styles.preferenceDivider} />
        <PreferenceSwitch
          label={text(locale, 'pushNotifications')}
          value={preferences.push}
          disabled={!!savingPreference || !pushAvailable || !preferences.in_app}
          busy={savingPreference === 'push'}
          onValueChange={value => void updatePushPreference(value)}
        />
        {!pushAvailable || !preferences.in_app ? <Text style={styles.availability}>{text(locale, 'pushDeliveryUnavailable')}</Text> : null}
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
            row.kind === 'abandoned_cart' && row.cart_item_count ? `${row.cart_item_count} ${locale === 'el' ? 'προϊόντα στο καλάθι' : 'items in your cart'}` : '',
          ].filter(Boolean);
          const title = row.order_no || row.ticket_no || row.title || text(locale, notificationKindKeys[row.kind]);
          const card = (
            <Card style={[styles.noticeCard, !row.read && styles.unreadCard, row.id === noticeId && styles.selectedCard]}>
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
              {row.kind === 'shop_shipment_update' && row.order_id ? <Link href={{ pathname: '/shop', params: { orderId: row.order_id } }} asChild>
                <Pressable accessibilityRole="button" style={styles.openButton}><Text style={styles.openText}>{locale === 'el' ? 'Άνοιγμα παραγγελίας καταστήματος' : 'Open Shop order'}</Text></Pressable>
              </Link> : null}
              {row.kind === 'abandoned_cart' ? <Link href={{ pathname: '/shop', params: { cart: '1' } }} asChild>
                <Pressable accessibilityRole="button" style={styles.openButton}><Text style={styles.openText}>{locale === 'el' ? 'Άνοιγμα καλαθιού' : 'Open saved cart'}</Text></Pressable>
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

function orderNoticeFirst(rows: MobilePortalNotification[], noticeId?: string | string[]) {
  const id = Array.isArray(noticeId) ? noticeId[0] : noticeId;
  const index = id ? rows.findIndex(row => row.id === id) : -1;
  if (index <= 0) return rows;
  return [rows[index], ...rows.slice(0, index), ...rows.slice(index + 1)];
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
  selectedCard: { borderColor: colors.accent, borderWidth: 2 },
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
