import { useEffect, useState } from 'react';
import { Pressable, StyleSheet, Text, View } from 'react-native';
import { Link } from 'expo-router';

import { listSupportTickets, type MobileSupportTicket } from '../../../auth/api';
import { useAuth } from '../../../auth/AuthProvider';
import { text, type Locale } from '../../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, typography, ErrorMessage, PrimaryButton } from '../../../ui/brand';

const statusKeys: Record<MobileSupportTicket['status'], 'ticketStatusOpen' | 'ticketStatusWorking' | 'ticketStatusWaiting' | 'ticketStatusResolved' | 'ticketStatusClosed'> = {
  open: 'ticketStatusOpen',
  working: 'ticketStatusWorking',
  waiting: 'ticketStatusWaiting',
  resolved: 'ticketStatusResolved',
  closed: 'ticketStatusClosed',
};

export default function SupportQueueScreen() {
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [tickets, setTickets] = useState<MobileSupportTicket[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState('');

  const load = async (refresh = false) => {
    if (!session) return;
    if (refresh) setRefreshing(true);
    else setLoading(true);
    setError('');
    try {
      setTickets(await listSupportTickets(session.access_token));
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
    void listSupportTickets(accessToken)
      .then(rows => { if (active) { setTickets(rows); setError(''); } })
      .catch(failure => { if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline')); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [accessToken, locale]);

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'support')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Text style={styles.title}>{text(locale, 'support')}</Text>
      <Text style={styles.subtitle}>{text(locale, 'supportIntro')}</Text>
      <Link href="/support/new" asChild>
        <Pressable accessibilityRole="button" style={styles.newButton}>
          <Text style={styles.newButtonText}>{text(locale, 'newSupportTicket')}</Text>
        </Pressable>
      </Link>
      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      <View style={styles.refresh}><PrimaryButton busy={refreshing} label={text(locale, 'refreshTickets')} onPress={() => void load(true)}/></View>
      {loading ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loading && tickets.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'noSupportTickets')}</Text></Card> : null}
      <View style={styles.ticketList}>
        {tickets.map(ticket => (
          <Link
            key={ticket.id}
            href={{ pathname: '/support/[ticketId]', params: { ticketId: ticket.id } }}
            asChild
          >
            <Pressable accessibilityRole="button">
              <Card style={styles.ticketCard}>
                <View style={styles.ticketTop}>
                  <Text style={styles.ticketNo}>{ticket.ticket_no || `${text(locale, 'ticket')} ${ticket.id.slice(0, 8)}`}</Text>
                  <View style={styles.status}><Text style={styles.statusText}>{text(locale, statusKeys[ticket.status] || 'ticketStatusOpen')}</Text></View>
                </View>
                <Text style={styles.subject}>{ticket.subject}</Text>
                <Text style={styles.meta}>
                  {text(locale, ticket.category === 'sales' ? 'ticketCategorySales' : 'ticketCategoryTechnical')}
                  {' · '}
                  {text(locale, ticket.priority === 'urgent' ? 'ticketPriorityUrgent' : ticket.priority === 'high' ? 'ticketPriorityHigh' : 'ticketPriorityNormal')}
                  {' · '}
                  {new Date(ticket.created_at).toLocaleDateString(locale === 'el' ? 'el-CY' : 'en-GB')}
                </Text>
              </Card>
            </Pressable>
          </Link>
        ))}
      </View>
    </AppScreen>
  );
}

const styles = StyleSheet.create({
  title: { color: colors.paper, ...typography.pageTitle, marginTop: 6 },
  subtitle: { color: colors.muted, ...typography.pageSubtitle, marginTop: 7, marginBottom: 10 },
  newButton: { minHeight: 54, borderRadius: 15, backgroundColor: colors.accent, justifyContent: 'center', alignItems: 'center', paddingHorizontal: 20, marginTop: 7, marginBottom: 10 },
  newButtonText: { color: colors.accentInk, fontSize: 15, fontWeight: '800', letterSpacing: 0.15 },
  refresh: { marginBottom: 18 },
  ticketList: { gap: 11 },
  ticketCard: { padding: 17 },
  ticketTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  ticketNo: { color: colors.accent, fontSize: 11, fontWeight: '800', letterSpacing: 0.7 },
  status: { borderRadius: 20, backgroundColor: colors.panelRaised, paddingHorizontal: 9, paddingVertical: 5 },
  statusText: { color: colors.paper, fontSize: 10, fontWeight: '700' },
  subject: { color: colors.paper, fontSize: 16, fontWeight: '700', marginTop: 12 },
  meta: { color: colors.muted, fontSize: 11, marginTop: 8 },
  muted: { color: colors.muted, fontSize: 13, lineHeight: 20 },
});
