import { useEffect, useRef, useState } from 'react';
import { Link, useLocalSearchParams } from 'expo-router';
import { Platform, Pressable, StyleSheet, Text, View } from 'react-native';
import * as FileSystem from 'expo-file-system/legacy';

import {
  getMobileFileOrder,
  listMobileFileOrderMessages,
  mobileFileAssetDownloadUrl,
  newMobileRequestKey,
  sendMobileFileOrderMessage,
  type MobileFileOrderDetail,
  type MobileFileOrderMessage,
} from '../../../auth/api';
import { useAuth } from '../../../auth/AuthProvider';
import { text, type Locale } from '../../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage, FormField, PrimaryButton, QuietButton } from '../../../ui/brand';

const orderStatusKeys: Record<string, 'fileStatusDraft' | 'fileStatusSubmitted' | 'fileStatusWorking' | 'fileStatusOnHold' | 'fileStatusRevisionRequested' | 'fileStatusPartiallyFulfilled' | 'fileStatusFulfilled' | 'fileStatusCancelled'> = {
  draft: 'fileStatusDraft', submitted: 'fileStatusSubmitted', working: 'fileStatusWorking', on_hold: 'fileStatusOnHold',
  revision_requested: 'fileStatusRevisionRequested', partially_fulfilled: 'fileStatusPartiallyFulfilled',
  fulfilled: 'fileStatusFulfilled', cancelled: 'fileStatusCancelled',
};
const itemStatusKeys: Record<string, 'fileItemDraft' | 'fileItemWorking' | 'fileItemQualityReview' | 'fileItemRevisionRequested' | 'fileItemFulfilled' | 'fileItemCancelled'> = {
  draft: 'fileItemDraft', working: 'fileItemWorking', quality_review: 'fileItemQualityReview',
  revision_requested: 'fileItemRevisionRequested', fulfilled: 'fileItemFulfilled', cancelled: 'fileItemCancelled',
};

function localizedName(name: MobileFileOrderDetail['items'][number]['name'], locale: Locale) {
  if (typeof name === 'string') return name;
  if (!name || typeof name !== 'object') return '';
  return name[locale] || name[locale === 'el' ? 'el-CY' : 'en-GB'] || name.name_en || name.en || name.name_el || name.el || Object.values(name)[0] || '';
}

function assetStatusLabel(status: string, locale: Locale) {
  const key = status === 'clean' ? 'assetClean' : status === 'pending' ? 'assetPending' : status === 'quarantined' ? 'assetQuarantined' : 'assetFailed';
  return text(locale, key);
}

function sizeLabel(size: number | undefined, locale: Locale) {
  if (!size || size < 1) return '';
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
}

export default function FileOrderDetailScreen() {
  const params = useLocalSearchParams<{ orderId?: string | string[] }>();
  const orderId = Array.isArray(params.orderId) ? params.orderId[0] : params.orderId;
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [loaded, setLoaded] = useState<{ orderId: string; order: MobileFileOrderDetail; messages: MobileFileOrderMessage[]; actionRequired: number } | null>(null);
  const [draft, setDraft] = useState('');
  const [replyTo, setReplyTo] = useState<{ id: string; body: string } | null>(null);
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [downloadingAssetId, setDownloadingAssetId] = useState<string | null>(null);
  const [savedAssetId, setSavedAssetId] = useState<string | null>(null);
  const [error, setError] = useState<{ orderId: string; message: string } | null>(null);
  const [sent, setSent] = useState(false);
  const pendingRequest = useRef<{ orderId: string; body: string; replyToId: string | null; key: string } | null>(null);

  const refresh = async () => {
    if (!accessToken || !orderId) return;
    setLoading(true);
    setError(null);
    try {
      const [order, conversation] = await Promise.all([
        getMobileFileOrder(accessToken, orderId),
        listMobileFileOrderMessages(accessToken, orderId),
      ]);
      setLoaded({ orderId, order, messages: conversation.messages, actionRequired: conversation.action_required });
    } catch (failure) {
      setError({ orderId, message: failure instanceof Error ? failure.message : text(locale, 'offline') });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    if (!accessToken || !orderId) return () => { active = false; };
    void Promise.all([getMobileFileOrder(accessToken, orderId), listMobileFileOrderMessages(accessToken, orderId)])
      .then(([order, conversation]) => {
        if (active) {
          setLoaded({ orderId, order, messages: conversation.messages, actionRequired: conversation.action_required });
          setError(null);
        }
      })
      .catch(failure => { if (active) setError({ orderId, message: failure instanceof Error ? failure.message : text(locale, 'offline') }); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accessToken, locale, orderId]);

  const current = loaded && loaded.orderId === orderId ? loaded : null;
  const order = current?.order ?? null;
  const messages = current?.messages ?? [];
  const actionRequired = current?.actionRequired ?? 0;
  const currentError = error && error.orderId === orderId ? error.message : '';
  const showLoading = loading || (!!orderId && !order && !currentError);

  const sendMessage = async () => {
    const body = draft.trim();
    if (!accessToken || !orderId || !order || body.length < 2 || sending) return;
    if (!pendingRequest.current || pendingRequest.current.orderId !== orderId
      || pendingRequest.current.body !== body || pendingRequest.current.replyToId !== (replyTo?.id ?? null)) {
      pendingRequest.current = { orderId, body, replyToId: replyTo?.id ?? null, key: newMobileRequestKey() };
    }
    setSending(true);
    setError(null);
    setSent(false);
    try {
      await sendMobileFileOrderMessage(accessToken, orderId, body, pendingRequest.current.key, pendingRequest.current.replyToId);
      pendingRequest.current = null;
      setDraft('');
      setReplyTo(null);
      setSent(true);
      await refresh();
    } catch (failure) {
      setError({ orderId, message: failure instanceof Error ? failure.message : text(locale, 'offline') });
    } finally {
      setSending(false);
    }
  };

  const saveFile = async (asset: MobileFileOrderDetail['assets'][number]) => {
    if (!accessToken || !orderId || asset.status !== 'clean' || downloadingAssetId) return;
    if (Platform.OS !== 'android' || !FileSystem.cacheDirectory) {
      setError({ orderId, message: text(locale, 'fileDownloadFailed') });
      return;
    }
    setDownloadingAssetId(asset.id);
    setSavedAssetId(null);
    setError(null);
    let tempUri: string | null = null;
    let targetUri: string | null = null;
    try {
      const picked = await FileSystem.StorageAccessFramework.requestDirectoryPermissionsAsync();
      if (!picked.granted) return;
      const safeId = asset.id.replace(/[^A-Za-z0-9_-]/g, '').slice(0, 80) || 'file';
      tempUri = `${FileSystem.cacheDirectory}rteq-${safeId}-${newMobileRequestKey()}.download`;
      const downloaded = await FileSystem.downloadAsync(mobileFileAssetDownloadUrl(asset.id), tempUri, {
        headers: { Authorization: `Bearer ${accessToken}` },
      });
      if (downloaded.status < 200 || downloaded.status >= 300) throw new Error('Download was rejected.');
      const original = (asset.original_filename || 'rteq-file').normalize('NFKC')
        .replace(/[<>:"/\\|?*\u0000-\u001f\u007f]/g, '_').replace(/[. ]+$/g, '').trim().slice(0, 120) || 'rteq-file';
      const dot = original.lastIndexOf('.');
      const stem = (dot > 0 ? original.slice(0, dot) : original).slice(0, 110) || 'rteq-file';
      const candidateMime = (asset.content_type || downloaded.mimeType || 'application/octet-stream').split(';', 1)[0].trim();
      const mimeType = /^[\w.+-]+\/[\w.+-]+$/.test(candidateMime) ? candidateMime : 'application/octet-stream';
      targetUri = await FileSystem.StorageAccessFramework.createFileAsync(picked.directoryUri, stem, mimeType);
      const base64 = await FileSystem.readAsStringAsync(downloaded.uri, { encoding: FileSystem.EncodingType.Base64 });
      await FileSystem.writeAsStringAsync(targetUri, base64, { encoding: FileSystem.EncodingType.Base64 });
      setSavedAssetId(asset.id);
    } catch {
      if (targetUri) await FileSystem.StorageAccessFramework.deleteAsync(targetUri).catch(() => undefined);
      setError({ orderId, message: text(locale, 'fileDownloadFailed') });
    } finally {
      if (tempUri) await FileSystem.deleteAsync(tempUri, { idempotent: true }).catch(() => undefined);
      setDownloadingAssetId(null);
    }
  };

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'fileServices')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Link href="/files" asChild>
        <Pressable accessibilityRole="button" style={styles.backLink}>
          <Text style={styles.backText}>‹ {text(locale, 'backToFileOrders')}</Text>
        </Pressable>
      </Link>
      {currentError ? <ErrorMessage>{currentError}</ErrorMessage> : null}
      {sent ? <Text style={styles.success}>{text(locale, 'fileMessageSent')}</Text> : null}
      {showLoading && !order ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {order ? <>
        <Card style={styles.orderCard}>
          <Text style={styles.orderNo}>{order.order_no || `${text(locale, 'fileOrder')} ${order.id.slice(0, 8)}`}</Text>
          <Text style={styles.title}>{text(locale, orderStatusKeys[order.status] || 'fileStatusSubmitted')}</Text>
          <Text style={styles.meta}>
            {[order.vehicle, order.ecu, new Date(order.created_at).toLocaleDateString(locale === 'el' ? 'el-CY' : 'en-GB')].filter(Boolean).join(' · ')}
          </Text>
          {order.notes ? <Text style={styles.note}>{order.notes}</Text> : null}
        </Card>

        <View style={styles.sectionHeader}><Text style={styles.sectionTitle}>{text(locale, 'fileOrderItems')}</Text></View>
        {(order.items ?? []).map(item => {
          const latestRevision = item.customer_revision_requests?.[item.customer_revision_requests.length - 1];
          return <Card key={item.id} style={styles.itemCard}>
            <View style={styles.itemTop}>
              <Text style={styles.itemName}>{localizedName(item.name, locale) || text(locale, 'fileOrder')}</Text>
              <Text style={styles.itemStatus}>{text(locale, itemStatusKeys[item.state ?? ''] || 'fileItemWorking')}</Text>
            </View>
            {item.fitment?.message ? <Text style={styles.fitment}>{item.fitment.message}</Text> : null}
            {latestRevision?.reason && ['pending', 'approved', 'accepted'].includes(latestRevision.status ?? '')
              ? <Text style={styles.revision}>{latestRevision.reason}</Text> : null}
          </Card>;
        })}

        <View style={styles.sectionHeader}><Text style={styles.sectionTitle}>{text(locale, 'fileOrderFiles')}</Text></View>
        {order.assets?.length ? order.assets.map(asset => (
          <Card key={asset.id} style={styles.assetCard}>
            <Text style={styles.assetName}>{asset.original_filename}</Text>
            <Text style={styles.meta}>
              {[assetStatusLabel(asset.status, locale), asset.category, sizeLabel(asset.size, locale)].filter(Boolean).join(' · ')}
            </Text>
            {asset.status === 'clean' ? <View style={styles.assetButton}>
              <PrimaryButton
                busy={downloadingAssetId === asset.id}
                disabled={!!downloadingAssetId}
                label={downloadingAssetId === asset.id ? text(locale, 'savingFile') : text(locale, 'saveFile')}
                onPress={() => void saveFile(asset)}
              />
              {savedAssetId === asset.id ? <Text style={styles.success}>{text(locale, 'fileSaved')}</Text> : null}
            </View> : null}
          </Card>
        )) : <Text style={styles.muted}>{text(locale, 'noOrderFiles')}</Text>}

        {order.status_history?.length ? <>
          <View style={styles.sectionHeader}><Text style={styles.sectionTitle}>{text(locale, 'fileOrderHistory')}</Text></View>
          {order.status_history.slice().reverse().map((entry, index) => (
            <Card key={entry.id || `${entry.occurred_at}-${index}`} style={styles.historyCard}>
              <Text style={styles.historyTitle}>
                {entry.to_status ? text(locale, orderStatusKeys[entry.to_status] || 'statusChanged') : text(locale, 'customerNote')}
              </Text>
              {entry.customer_message ? <Text style={styles.messageBody}>{entry.customer_message}</Text> : null}
              <Text style={styles.date}>{new Date(entry.occurred_at).toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB')}</Text>
            </Card>
          ))}
        </> : null}

        <View style={styles.sectionHeader}>
          <Text style={styles.sectionTitle}>{text(locale, 'fileOrderConversation')}</Text>
          {actionRequired > 0 ? <Text style={styles.actionRequired}>{text(locale, 'fileMessageActionRequired')}</Text> : null}
        </View>
        {messages.length ? messages.map(message => (
          <Card key={message.id} style={styles.messageCard}>
            <View style={styles.messageHeader}>
              <Text style={styles.author}>{message.author_name}</Text>
              <Text style={styles.date}>{new Date(message.created_at).toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB')}</Text>
            </View>
            <Text style={styles.messageBody}>{message.body}</Text>
            {message.kind === 'information_request' && !message.answered ? <View style={styles.answerButton}>
              <PrimaryButton
                label={text(locale, 'replyToRequest')}
                onPress={() => { setReplyTo({ id: message.id, body: message.body }); setSent(false); }}
              />
            </View> : null}
          </Card>
        )) : <Text style={styles.muted}>{text(locale, 'noFileOrderMessages')}</Text>}

        <View style={styles.replyForm}>
          {replyTo ? <View style={styles.replyingRow}>
            <Text style={styles.replyingLabel}>{text(locale, 'replyingToRequest')}: {replyTo.body}</Text>
            <QuietButton label={text(locale, 'cancelReply')} onPress={() => setReplyTo(null)} />
          </View> : null}
          <FormField
            label={text(locale, 'fileMessagePlaceholder')}
            value={draft}
            onChangeText={value => { setDraft(value); setSent(false); }}
            multiline
            maxLength={5000}
            textAlignVertical="top"
            style={styles.replyInput}
          />
          <PrimaryButton
            busy={sending}
            disabled={draft.trim().length < 2 || showLoading}
            label={sending ? text(locale, 'sendingFileMessage') : text(locale, 'sendFileMessage')}
            onPress={() => void sendMessage()}
          />
        </View>
        <View style={styles.refreshButton}>
          <PrimaryButton busy={loading} label={text(locale, 'refreshDetail')} onPress={() => void refresh()} />
        </View>
      </> : null}
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  backLink: { paddingVertical: 10, marginBottom: 8 },
  backText: { color: colors.accent, fontSize: 13, fontWeight: '700' },
  orderCard: { padding: 18 },
  orderNo: { color: colors.accent, fontSize: 11, fontWeight: '800', letterSpacing: 0.8 },
  title: { color: colors.paper, fontSize: 20, lineHeight: 27, fontWeight: '800', marginTop: 9 },
  meta: { color: colors.muted, fontSize: 11, marginTop: 8 },
  note: { color: colors.paper, fontSize: 13, lineHeight: 19, marginTop: 13 },
  sectionHeader: { marginTop: 24, marginBottom: 10 },
  sectionTitle: { color: colors.paper, fontSize: 16, fontWeight: '800' },
  itemCard: { padding: 15, marginBottom: 9 },
  itemTop: { flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', gap: 10 },
  itemName: { color: colors.paper, fontSize: 14, lineHeight: 19, fontWeight: '700', flex: 1 },
  itemStatus: { color: colors.accent, fontSize: 10, fontWeight: '700', textAlign: 'right' },
  fitment: { color: colors.muted, fontSize: 11, lineHeight: 17, marginTop: 8 },
  revision: { color: '#F3D7A1', fontSize: 12, lineHeight: 18, marginTop: 8 },
  assetCard: { padding: 14, marginBottom: 8 },
  assetName: { color: colors.paper, fontSize: 13, fontWeight: '700' },
  assetButton: { marginTop: 13 },
  historyCard: { padding: 14, marginBottom: 8 },
  historyTitle: { color: colors.accent, fontSize: 12, fontWeight: '800' },
  messageCard: { padding: 15, marginBottom: 9 },
  messageHeader: { flexDirection: 'row', justifyContent: 'space-between', gap: 10 },
  author: { color: colors.accent, fontSize: 12, fontWeight: '800', flexShrink: 1 },
  date: { color: colors.muted, fontSize: 10 },
  messageBody: { color: colors.paper, fontSize: 13, lineHeight: 20, marginTop: 10 },
  answerButton: { marginTop: 14 },
  actionRequired: { color: '#F3D7A1', fontSize: 11, lineHeight: 16, marginTop: 6 },
  replyForm: { marginTop: 22 },
  replyingRow: { gap: 8, marginBottom: 12, padding: 12, borderRadius: 12, backgroundColor: colors.panelRaised },
  replyingLabel: { color: colors.accent, fontSize: 12, lineHeight: 18, fontWeight: '700' },
  replyInput: { minHeight: 120, paddingTop: 14 },
  refreshButton: { marginTop: 15 },
  muted: { color: colors.muted, fontSize: 13, lineHeight: 20 },
  success: { color: colors.good, fontSize: 13, marginBottom: 10 },
});
