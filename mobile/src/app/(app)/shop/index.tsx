import { useCallback, useEffect, useMemo, useState } from 'react';
import { Linking, Pressable, StyleSheet, Text, View } from 'react-native';
import { Link, useLocalSearchParams } from 'expo-router';

import {
  getMobileSavedCart,
  listMobileShopOrders,
  listMobileShopShipments,
  type MobileSavedCart,
  type MobileShopOrder,
  type MobileShopShipment,
} from '../../../auth/api';
import { useAuth } from '../../../auth/AuthProvider';
import { text, type Locale } from '../../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage, PrimaryButton } from '../../../ui/brand';

const webOrigin = (process.env.EXPO_PUBLIC_WEB_ORIGIN || '').replace(/\/+$/, '');
const shopCartUrl = /^https:\/\/[a-z0-9.-]+(?::\d+)?$/i.test(webOrigin) ? webOrigin + '/portal/shop/cart' : '';

function localizedName(value: Record<string, string> | undefined, locale: Locale) {
  return value?.[locale] || value?.[locale === 'el' ? 'en' : 'el'] || value?.en || value?.el || '';
}

function money(value: number | undefined, currency: string | undefined, locale: Locale) {
  if (!Number.isInteger(value) || !currency || !/^[A-Z]{3}$/.test(currency)) return '—';
  return new Intl.NumberFormat(locale === 'el' ? 'el-CY' : 'en-GB', {
    style: 'currency', currency,
  }).format(value! / 100);
}

export default function ShopScreen() {
  const { session } = useAuth();
  const params = useLocalSearchParams<{ orderId?: string; cart?: string }>();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [orders, setOrders] = useState<MobileShopOrder[]>([]);
  const [shipments, setShipments] = useState<MobileShopShipment[]>([]);
  const [cart, setCart] = useState<MobileSavedCart | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');
  const selectedOrder = useMemo(() => orders.find(order => order.id === params.orderId), [orders, params.orderId]);

  const load = useCallback(async (refresh = false) => {
    if (!accessToken) return;
    if (refresh) setRefreshing(true);
    else setLoading(true);
    setError('');
    try {
      const [rows, saved] = await Promise.all([
        listMobileShopOrders(accessToken),
        params.cart === '1' ? getMobileSavedCart(accessToken) : Promise.resolve(null),
      ]);
      setOrders(rows);
      setCart(saved);
      if (params.orderId) {
        setShipments(await listMobileShopShipments(accessToken, params.orderId));
      } else {
        setShipments([]);
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [accessToken, params.cart, params.orderId, locale]);

  useEffect(() => {
    const timer = setTimeout(() => { void load(); }, 0);
    return () => clearTimeout(timer);
  }, [load]);

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={locale === 'el' ? 'RTEQ · Κατάστημα' : 'RTEQ · Shop'}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Text style={styles.title}>{locale === 'el' ? 'Το κατάστημά μου' : 'My Shop'}</Text>
      <Text style={styles.subtitle}>
        {locale === 'el' ? 'Οι παραγγελίες σας και οι ενημερώσεις αποστολής.' : 'Your orders and shipment updates.'}
      </Text>
      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      {params.cart === '1' ? (
        <Card style={styles.cartCard}>
          <Text style={styles.sectionTitle}>{locale === 'el' ? 'Το αποθηκευμένο καλάθι σας' : 'Your saved cart'}</Text>
          <Text style={styles.detail}>
            {cart ? (locale === 'el' ? `${cart.items.length} είδη στο καλάθι` : `${cart.items.length} items saved`) : (locale === 'el' ? 'Φόρτωση καλαθιού…' : 'Loading saved cart…')}
          </Text>
          {cart?.items.map((item, index) => (
            <Text key={item.product_id + ':' + (item.variant_id || '') + ':' + index} style={styles.detail}>
              {localizedName(item.title, locale) || item.sku || item.product_id}{localizedName(item.variant_name, locale) ? ' · ' + localizedName(item.variant_name, locale) : item.variant_id ? ' · ' + item.variant_id : ''} × {item.quantity}
            </Text>
          ))}
          {shopCartUrl ? <Pressable accessibilityRole="button" style={styles.action} onPress={() => Linking.openURL(shopCartUrl)}>
            <Text style={styles.actionText}>{locale === 'el' ? 'Συνέχεια στο κατάστημα' : 'Continue in Shop'}</Text>
          </Pressable> : <Text style={styles.detail}>{locale === 'el' ? 'Ανοίξτε το κατάστημα RTEQ στον ιστότοπό σας για επεξεργασία του καλαθιού.' : 'Open the RTEQ Shop on your configured website to edit the cart.'}</Text>}
        </Card>
      ) : null}
      {selectedOrder ? (
        <Card style={styles.orderCard}>
          <Text style={styles.sectionTitle}>{selectedOrder.order_no || selectedOrder.id}</Text>
          <Text style={styles.detail}>{locale === 'el' ? 'Πληρωμή' : 'Payment'} · {selectedOrder.payment_status || '—'}</Text>
          <Text style={styles.detail}>{locale === 'el' ? 'Εκτέλεση' : 'Fulfilment'} · {selectedOrder.fulfilment_status || '—'}</Text>
          <Text style={styles.total}>{money(selectedOrder.amount_total_minor, selectedOrder.currency, locale)}</Text>
          {(selectedOrder.items || []).map((item, index) => (
            <View key={item.product_id + ':' + index} style={styles.line}>
              <Text style={styles.detail}>{item.title || item.sku || item.product_id || 'Item'} × {item.quantity || 1}</Text>
              {Number.isInteger(item.total_minor) ? <Text style={styles.detail}>{money(item.total_minor, selectedOrder.currency, locale)}</Text> : null}
            </View>
          ))}
          {shipments.map(shipment => (
            <View key={shipment.id} style={styles.shipment}>
              <Text style={styles.sectionTitle}>{locale === 'el' ? 'Αποστολή' : 'Shipment'} · {shipment.status.replaceAll('_', ' ')}</Text>
              <Text style={styles.detail}>{[shipment.carrier, shipment.tracking_number].filter(Boolean).join(' · ')}</Text>
              {shipment.tracking_url ? <Pressable onPress={() => Linking.openURL(shipment.tracking_url!)}><Text style={styles.actionText}>{locale === 'el' ? 'Παρακολούθηση αποστολής' : 'Track shipment'}</Text></Pressable> : null}
              {shipment.customer_message ? <Text style={styles.detail}>{shipment.customer_message}</Text> : null}
            </View>
          ))}
        </Card>
      ) : null}
      <View style={styles.sectionHeader}>
        <Text style={styles.sectionTitle}>{locale === 'el' ? 'Παραγγελίες' : 'Orders'}</Text>
      </View>
      {loading ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loading && orders.length === 0 ? <Card><Text style={styles.muted}>{locale === 'el' ? 'Δεν υπάρχουν παραγγελίες.' : 'No Shop orders yet.'}</Text></Card> : null}
      <View style={styles.list}>
        {orders.map(order => (
          <Link key={order.id} href={{ pathname: '/shop', params: { orderId: order.id } }} asChild>
            <Pressable accessibilityRole="button">
              <Card style={[styles.orderCard, order.id === params.orderId && styles.selected]}>
                <Text style={styles.orderNo}>{order.order_no || order.id}</Text>
                <Text style={styles.detail}>{order.payment_status || '—'} · {order.fulfilment_status || '—'}</Text>
                <Text style={styles.total}>{money(order.amount_total_minor, order.currency, locale)}</Text>
                <Text style={styles.detail}>{new Date(order.created_at).toLocaleDateString(locale === 'el' ? 'el-CY' : 'en-GB')}</Text>
              </Card>
            </Pressable>
          </Link>
        ))}
      </View>
      <View style={styles.refresh}>
        <PrimaryButton busy={refreshing} label={locale === 'el' ? 'Ανανέωση' : 'Refresh'} onPress={() => void load(true)} />
      </View>
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  title: { color: colors.paper, fontSize: 25, fontWeight: '800', marginTop: 6 },
  subtitle: { color: colors.muted, fontSize: 13, lineHeight: 20, marginTop: 7, marginBottom: 10 },
  sectionHeader: { marginTop: 22, marginBottom: 10 },
  sectionTitle: { color: colors.paper, fontSize: 15, fontWeight: '800' },
  list: { gap: 10 },
  orderCard: { padding: 16 },
  cartCard: { padding: 16, marginTop: 12 },
  selected: { borderColor: colors.accent, borderWidth: 2 },
  orderNo: { color: colors.accent, fontSize: 12, fontWeight: '800' },
  detail: { color: colors.muted, fontSize: 12, lineHeight: 18, marginTop: 6 },
  total: { color: colors.paper, fontSize: 17, fontWeight: '800', marginTop: 8 },
  line: { flexDirection: 'row', justifyContent: 'space-between', gap: 8, paddingVertical: 5, borderBottomWidth: 1, borderBottomColor: colors.line },
  shipment: { borderTopWidth: 1, borderTopColor: colors.line, marginTop: 12, paddingTop: 12 },
  action: { backgroundColor: colors.accent, borderRadius: 12, padding: 12, marginTop: 12, alignItems: 'center' },
  actionText: { color: colors.accentInk, fontWeight: '800', fontSize: 12 },
  refresh: { marginTop: 18 },
  muted: { color: colors.muted, fontSize: 13, lineHeight: 20 },
});
