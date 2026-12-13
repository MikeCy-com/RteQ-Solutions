import { useEffect, useState } from 'react';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import { listMobileFileOrders, type MobileFileOrderItem, type MobileFileOrderSummary } from '../../../auth/api';
import { useAuth } from '../../../auth/AuthProvider';
import { text, type Locale } from '../../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, typography, ErrorMessage, PrimaryButton } from '../../../ui/brand';

const statusKeys: Record<string, 'fileStatusDraft' | 'fileStatusSubmitted' | 'fileStatusWorking' | 'fileStatusOnHold' | 'fileStatusRevisionRequested' | 'fileStatusPartiallyFulfilled' | 'fileStatusFulfilled' | 'fileStatusCancelled'> = {
  draft: 'fileStatusDraft', submitted: 'fileStatusSubmitted', working: 'fileStatusWorking', on_hold: 'fileStatusOnHold',
  revision_requested: 'fileStatusRevisionRequested', partially_fulfilled: 'fileStatusPartiallyFulfilled',
  fulfilled: 'fileStatusFulfilled', cancelled: 'fileStatusCancelled',
};

function localizedName(name: MobileFileOrderItem['name'], locale: Locale) {
  if (typeof name === 'string') return name;
  if (!name || typeof name !== 'object') return '';
  const values = name as Record<string, string>;
  return values[locale] || values[locale === 'el' ? 'el-CY' : 'en-GB'] || values.name_en || values.en || values.name_el || values.el || Object.values(values)[0] || '';
}

export default function FileOrdersScreen() {
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [orders, setOrders] = useState<MobileFileOrderSummary[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadingMore, setLoadingMore] = useState(false);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const load = async (refresh = false) => {
    if (!accessToken) return;
    if (refresh) { setRefreshing(true); setCursor(null); }
    else if (cursor) setLoadingMore(true);
    else setLoading(true);
    setError('');
    try {
      const result = await listMobileFileOrders(accessToken, refresh ? null : cursor);
      setOrders(previous => refresh || !cursor ? result.items : [...previous, ...result.items.filter(item => !previous.some(row => row.id === item.id))]);
      setCursor(result.next_cursor);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setLoading(false);
      setLoadingMore(false);
      setRefreshing(false);
    }
  };

  useEffect(() => {
    let active = true;
    if (!accessToken) return () => { active = false; };
    void listMobileFileOrders(accessToken)
      .then(result => { if (active) { setOrders(result.items); setCursor(result.next_cursor); setError(''); } })
      .catch(failure => { if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline')); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accessToken, locale]);

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'fileServices')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Text style={styles.title}>{text(locale, 'fileServices')}</Text>
      <Text style={styles.subtitle}>{text(locale, 'fileServicesIntro')}</Text>
      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      <View style={styles.refresh}><PrimaryButton busy={refreshing} label={text(locale, 'refreshFileOrders')} onPress={() => void load(true)} /></View>
      {loading ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loading && orders.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'noFileOrders')}</Text></Card> : null}
      <View style={styles.orderList}>
        {orders.map(order => {
          const statusKey = statusKeys[order.status] || 'fileStatusSubmitted';
          const names = (order.items ?? []).map(item => localizedName(item.name, locale)).filter(Boolean);
          return (
            <Link key={order.id} href={{ pathname: '/files/[orderId]', params: { orderId: order.id } }} asChild>
              <Pressable accessibilityRole="button">
                <Card style={styles.orderCard}>
                  <View style={styles.orderTop}>
                    <Text style={styles.orderNo}>{order.order_no || `${text(locale, 'fileOrder')} ${order.id.slice(0, 8)}`}</Text>
                    <View style={styles.status}><Text style={styles.statusText}>{text(locale, statusKey)}</Text></View>
                  </View>
                  <Text style={styles.services} numberOfLines={2}>{names.join(' · ') || text(locale, 'fileOrderItems')}</Text>
                  <Text style={styles.meta}>
                    {[order.vehicle, new Date(order.created_at).toLocaleDateString(locale === 'el' ? 'el-CY' : 'en-GB')].filter(Boolean).join(' · ')}
                  </Text>
                </Card>
              </Pressable>
            </Link>
          );
        })}
      </View>
      {cursor ? <View style={styles.more}><PrimaryButton busy={loadingMore} label={text(locale, 'loadMore')} onPress={() => void load()} /></View> : null}
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  title: { color: colors.paper, ...typography.pageTitle, marginTop: 6 },
  subtitle: { color: colors.muted, ...typography.pageSubtitle, marginTop: 7, marginBottom: 10 },
  refresh: { marginBottom: 18 },
  orderList: { gap: 11 },
  orderCard: { padding: 17 },
  orderTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  orderNo: { color: colors.accent, fontSize: 11, fontWeight: '800', letterSpacing: 0.7, flexShrink: 1 },
  status: { borderRadius: 20, backgroundColor: colors.panelRaised, paddingHorizontal: 9, paddingVertical: 5 },
  statusText: { color: colors.paper, fontSize: 10, fontWeight: '700' },
  services: { color: colors.paper, fontSize: 15, lineHeight: 21, fontWeight: '700', marginTop: 13 },
  meta: { color: colors.muted, fontSize: 11, marginTop: 8 },
  more: { marginTop: 18 },
  muted: { color: colors.muted, fontSize: 13, lineHeight: 20 },
});
