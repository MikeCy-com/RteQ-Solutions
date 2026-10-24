import { useEffect, useRef, useState } from 'react';
import { Link, useLocalSearchParams } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import {
  getSupportTicket,
  newMobileRequestKey,
  replyToSupportTicket,
  type MobileSupportTicketDetail,
} from '../../../auth/api';
import { useAuth } from '../../../auth/AuthProvider';
import { text, type Locale } from '../../../i18n/strings';
import {
  AppScreen,
  BrandHeader,
  Card,
  colors,
  ErrorMessage,
  FormField,
  PrimaryButton,
} from '../../../ui/brand';

const statusKeys: Record<string, 'ticketStatusOpen' | 'ticketStatusWorking' | 'ticketStatusWaiting' | 'ticketStatusResolved' | 'ticketStatusClosed'> = {
  open: 'ticketStatusOpen',
  working: 'ticketStatusWorking',
  waiting: 'ticketStatusWaiting',
  resolved: 'ticketStatusResolved',
  closed: 'ticketStatusClosed',
};

export default function SupportTicketScreen() {
  const params = useLocalSearchParams<{ ticketId?: string | string[] }>();
  const ticketId = Array.isArray(params.ticketId) ? params.ticketId[0] : params.ticketId;
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [loaded, setLoaded] = useState<{ ticketId: string; ticket: MobileSupportTicketDetail } | null>(null);
  const [draft, setDraft] = useState('');
  const [loading, setLoading] = useState(true);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<{ ticketId: string; message: string } | null>(null);
  const [sent, setSent] = useState(false);
  const pendingRequest = useRef<{ body: string; key: string } | null>(null);

  const refresh = async () => {
    if (!accessToken || !ticketId) return;
    setLoading(true);
    setError(null);
    try {
      setLoaded({ ticketId, ticket: await getSupportTicket(accessToken, ticketId) });
    } catch (failure) {
      setError({ ticketId, message: failure instanceof Error ? failure.message : text(locale, 'offline') });
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    let active = true;
    if (!accessToken || !ticketId) return () => { active = false; };
    void getSupportTicket(accessToken, ticketId)
      .then(value => { if (active) { setLoaded({ ticketId, ticket: value }); setError(null); } })
      .catch(failure => { if (active) setError({ ticketId, message: failure instanceof Error ? failure.message : text(locale, 'offline') }); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accessToken, locale, ticketId]);

  const ticket = loaded && loaded.ticketId === ticketId ? loaded.ticket : null;
  const currentError = error && error.ticketId === ticketId ? error.message : '';
  const showLoading = loading || (!!ticketId && !ticket && !currentError);

  const sendReply = async () => {
    const body = draft.trim();
    if (!accessToken || !ticketId || !ticket || !body || sending) return;
    if (!pendingRequest.current || pendingRequest.current.body !== body) {
      pendingRequest.current = { body, key: newMobileRequestKey() };
    }
    setSending(true);
    setError(null);
    setSent(false);
    try {
      await replyToSupportTicket(accessToken, ticketId, body, pendingRequest.current.key);
      pendingRequest.current = null;
      setDraft('');
      setSent(true);
      await refresh();
    } catch (failure) {
      setError({ ticketId, message: failure instanceof Error ? failure.message : text(locale, 'offline') });
    } finally {
      setSending(false);
    }
  };

  const visibleMessages = ticket?.messages?.filter(message => !message.internal) ?? [];
  const closed = ticket?.status === 'closed';
  const entitlementRequired = ticket?.category === 'technical' && ticket.eligible === false;

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'support')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Link href="/support" asChild>
        <Pressable accessibilityRole="button" style={styles.backLink}>
          <Text style={styles.backText}>‹ {text(locale, 'backToSupport')}</Text>
        </Pressable>
      </Link>
      {currentError ? <ErrorMessage>{currentError}</ErrorMessage> : null}
      {sent ? <Text style={styles.success}>{text(locale, 'replySent')}</Text> : null}
      {showLoading && !ticket ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {ticket ? <>
        <Card style={styles.ticketCard}>
          <Text style={styles.ticketNo}>{ticket.ticket_no || ticket.id.slice(0, 8)}</Text>
          <Text style={styles.subject}>{ticket.subject}</Text>
          <Text style={styles.meta}>
            {text(locale, ticket.category === 'sales' ? 'ticketCategorySales' : 'ticketCategoryTechnical')}
            {' · '}
            {text(locale, statusKeys[ticket.status] || 'ticketStatusOpen')}
          </Text>
        </Card>

        <View style={styles.sectionHeader}><Text style={styles.sectionTitle}>{text(locale, 'messages')}</Text></View>
        {visibleMessages.length ? visibleMessages.map(message => (
          <Card key={message.id} style={styles.messageCard}>
            <View style={styles.messageHeader}>
              <Text style={styles.author}>{message.author_name}</Text>
              <Text style={styles.date}>{new Date(message.created_at).toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB')}</Text>
            </View>
            <Text style={styles.messageBody}>{message.body}</Text>
          </Card>
        )) : <Text style={styles.muted}>{text(locale, 'noMessages')}</Text>}

        <View style={styles.sectionHeader}><Text style={styles.sectionTitle}>{text(locale, 'attachments')}</Text></View>
        {ticket.attachments?.length ? ticket.attachments.map(file => (
          <Card key={file.id} style={styles.fileCard}>
            <Text style={styles.fileName}>{file.original_filename}</Text>
            <Text style={styles.date}>{file.status}</Text>
          </Card>
        )) : <Text style={styles.muted}>{text(locale, 'noAttachments')}</Text>}

        {closed ? <Text style={styles.notice}>{text(locale, 'replyTicketClosed')}</Text> : null}
        {entitlementRequired ? <Text style={styles.notice}>{text(locale, 'replyNeedsEntitlement')}</Text> : null}
        {!closed && !entitlementRequired ? <View style={styles.replyForm}>
          <FormField
            label={text(locale, 'replyPlaceholder')}
            value={draft}
            onChangeText={value => { setDraft(value); setSent(false); }}
            multiline
            maxLength={5000}
            textAlignVertical="top"
            style={styles.replyInput}
          />
          <PrimaryButton
            busy={sending}
            disabled={!draft.trim() || showLoading}
            label={sending ? text(locale, 'sendingReply') : text(locale, 'sendReply')}
            onPress={() => void sendReply()}
          />
        </View> : null}
        <View style={styles.refreshButton}>
          <PrimaryButton busy={loading} label={text(locale, 'refreshDetail')} onPress={() => void refresh()}/>
        </View>
      </> : null}
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  backLink: { paddingVertical: 10, marginBottom: 8 },
  backText: { color: colors.accent, fontSize: 13, fontWeight: '700' },
  ticketCard: { padding: 18 },
  ticketNo: { color: colors.accent, fontSize: 11, fontWeight: '800', letterSpacing: 0.8 },
  subject: { color: colors.paper, fontSize: 20, lineHeight: 27, fontWeight: '800', marginTop: 9 },
  meta: { color: colors.muted, fontSize: 12, marginTop: 8 },
  sectionHeader: { marginTop: 24, marginBottom: 10 },
  sectionTitle: { color: colors.paper, fontSize: 16, fontWeight: '800' },
  messageCard: { padding: 15, marginBottom: 9 },
  messageHeader: { flexDirection: 'row', justifyContent: 'space-between', gap: 10 },
  author: { color: colors.accent, fontSize: 12, fontWeight: '800', flexShrink: 1 },
  date: { color: colors.muted, fontSize: 10 },
  messageBody: { color: colors.paper, fontSize: 14, lineHeight: 21, marginTop: 11 },
  fileCard: { padding: 14, marginBottom: 8 },
  fileName: { color: colors.paper, fontSize: 13, fontWeight: '700' },
  notice: { color: '#F3D7A1', fontSize: 13, lineHeight: 20, marginTop: 18 },
  replyForm: { marginTop: 22 },
  replyInput: { minHeight: 120, paddingTop: 14 },
  refreshButton: { marginTop: 15 },
  muted: { color: colors.muted, fontSize: 13, lineHeight: 20 },
  success: { color: colors.good, fontSize: 13, marginBottom: 10 },
});
