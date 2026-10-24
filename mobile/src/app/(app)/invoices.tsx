import { useEffect, useState } from 'react';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import {
  getMobileWalletFinance,
  listMobileWalletAccounts,
  type MobileCreditNote,
  type MobileCustomerInvoice,
  type MobileFinanceTotals,
  type MobileWalletAccount,
} from '../../auth/api';
import { useAuth } from '../../auth/AuthProvider';
import { text, type Locale, type MessageKey } from '../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage } from '../../ui/brand';

const statusLabels: Record<MobileCustomerInvoice['status'], MessageKey> = {
  issued: 'invoiceStatusIssued',
  paid: 'invoiceStatusPaid',
  partially_paid: 'invoiceStatusPartiallyPaid',
  overdue: 'invoiceStatusOverdue',
};

export default function InvoicesScreen() {
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [accounts, setAccounts] = useState<MobileWalletAccount[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState('');
  const [invoices, setInvoices] = useState<MobileCustomerInvoice[]>([]);
  const [creditNotes, setCreditNotes] = useState<MobileCreditNote[]>([]);
  const [totals, setTotals] = useState<Record<string, MobileFinanceTotals>>({});
  const [expandedInvoiceId, setExpandedInvoiceId] = useState<string | null>(null);
  const [loadingAccounts, setLoadingAccounts] = useState(true);
  const [loadingInvoices, setLoadingInvoices] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [reloadVersion, setReloadVersion] = useState(0);
  const [error, setError] = useState('');

  useEffect(() => {
    let active = true;
    if (!accessToken) return () => { active = false; };
    void listMobileWalletAccounts(accessToken).then(rows => {
      if (!active) return;
      setAccounts(rows);
      setSelectedAccountId(current => current || (rows.length === 1 ? rows[0].id : ''));
      setError('');
      if (rows.length !== 1) setLoadingInvoices(false);
    }).catch(failure => {
      if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    }).finally(() => {
      if (active) setLoadingAccounts(false);
    });
    return () => { active = false; };
  }, [accessToken, locale]);

  useEffect(() => {
    let active = true;
    if (!accessToken || !selectedAccountId) return () => { active = false; };
    void getMobileWalletFinance(accessToken, selectedAccountId).then(result => {
      if (!active) return;
      setInvoices(result.invoices ?? []);
      setCreditNotes(result.credit_notes ?? []);
      setTotals(result.totals_by_currency ?? {});
      setError('');
    }).catch(failure => {
      if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    }).finally(() => {
      if (active) {
        setLoadingInvoices(false);
        setRefreshing(false);
      }
    });
    return () => { active = false; };
  }, [accessToken, locale, reloadVersion, selectedAccountId]);

  const chooseAccount = (id: string) => {
    setSelectedAccountId(id);
    setInvoices([]);
    setCreditNotes([]);
    setTotals({});
    setExpandedInvoiceId(null);
    setLoadingInvoices(true);
    setError('');
  };

  const refresh = () => {
    if (!selectedAccountId || refreshing) return;
    setRefreshing(true);
    setLoadingInvoices(true);
    setReloadVersion(value => value + 1);
  };

  const selectedAccount = accounts.find(account => account.id === selectedAccountId);
  const formatMoney = (minor: number | null | undefined, currency: string) => {
    if (minor === null || minor === undefined || !Number.isFinite(minor)) return '—';
    try {
      const formatter = new Intl.NumberFormat(locale === 'el' ? 'el-CY' : 'en-GB', {
        style: 'currency', currency,
      });
      const fractionDigits = formatter.resolvedOptions().maximumFractionDigits ?? 2;
      const divisor = 10 ** fractionDigits;
      return formatter.format(minor / divisor);
    } catch {
      return '—';
    }
  };
  const formatDate = (value?: string | null) => {
    if (!value) return '—';
    const date = new Date(value);
    return Number.isNaN(date.getTime()) ? value : date.toLocaleDateString(locale === 'el' ? 'el-CY' : 'en-GB');
  };
  const summary = Object.entries(totals).sort(([a], [b]) => a.localeCompare(b));

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'invoices')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <View style={styles.titleRow}>
        <View style={styles.titleCopy}>
          <Text accessibilityRole="header" style={styles.title}>{text(locale, 'invoices')}</Text>
          <Text style={styles.subtitle}>{text(locale, 'invoicesIntro')}</Text>
        </View>
        <Pressable accessibilityRole="button" onPress={refresh} disabled={!selectedAccountId || refreshing} style={styles.refreshButton}>
          <Text style={styles.refreshText}>{refreshing ? '…' : text(locale, 'refresh')}</Text>
        </Pressable>
      </View>

      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      {loadingAccounts ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loadingAccounts && accounts.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'invoicesNoAccounts')}</Text></Card> : null}

      {accounts.length > 1 ? (
        <View style={styles.accountSection}>
          <Text style={styles.sectionTitle}>{text(locale, 'invoicesChooseAccount')}</Text>
          <View style={styles.accountList}>
            {accounts.map(account => (
              <Pressable
                accessibilityRole="button"
                accessibilityState={{ selected: selectedAccountId === account.id }}
                key={account.id}
                onPress={() => chooseAccount(account.id)}
                style={[styles.accountButton, selectedAccountId === account.id && styles.accountButtonSelected]}
              >
                <View style={[styles.accountDot, selectedAccountId === account.id && styles.accountDotSelected]} />
                <Text numberOfLines={2} style={styles.accountLabel}>{account.business_name || account.name || account.id}</Text>
              </Pressable>
            ))}
          </View>
        </View>
      ) : selectedAccount ? (
        <View style={styles.accountHeading}><Text style={styles.accountName}>{selectedAccount.business_name || selectedAccount.name || selectedAccount.id}</Text></View>
      ) : null}

      {loadingInvoices && selectedAccountId ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loadingInvoices && summary.length ? (
        <View style={styles.summaryList}>
          {summary.map(([currency, amounts]) => (
            <Card key={currency} style={styles.summaryCard}>
              <Text style={styles.currencyLabel}>{currency}</Text>
              <View style={styles.summaryGrid}>
                <SummaryValue label={text(locale, 'invoiceSummaryInvoiced')} value={formatMoney(amounts.invoiced_minor, currency)} />
                <SummaryValue label={text(locale, 'invoiceSummaryPaid')} value={formatMoney(amounts.paid_minor, currency)} />
                <SummaryValue label={text(locale, 'invoiceSummaryOutstanding')} value={formatMoney(amounts.outstanding_minor, currency)} />
                <SummaryValue label={text(locale, 'invoiceSummaryOverdue')} value={formatMoney(amounts.overdue_minor, currency)} accent />
              </View>
            </Card>
          ))}
        </View>
      ) : null}

      <View style={styles.sectionHeading}><Text style={styles.sectionTitle}>{text(locale, 'invoices')}</Text></View>
      {!loadingInvoices && invoices.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'invoicesNone')}</Text></Card> : null}
      <View style={styles.invoiceList}>
        {invoices.map(invoice => {
          const expanded = expandedInvoiceId === invoice.id;
          const relatedCredits = creditNotes.filter(note => note.invoice_id === invoice.id);
          const total = invoice.amount_total_minor ?? invoice.total_minor;
          const statusLabel = statusLabels[invoice.status] ?? 'invoiceStatusIssued';
          return (
            <Card key={invoice.id} style={styles.invoiceCard}>
              <Pressable
                accessibilityRole="button"
                accessibilityState={{ expanded }}
                onPress={() => setExpandedInvoiceId(expanded ? null : invoice.id)}
                style={styles.invoiceButton}
              >
                <View style={styles.invoiceCopy}>
                  <Text style={styles.invoiceNumber}>{invoice.invoice_no || text(locale, 'invoiceNumber')}</Text>
                  <Text style={styles.invoiceMeta}>{text(locale, 'invoiceIssued')}: {formatDate(invoice.issued_at)}</Text>
                  {invoice.due_date ? <Text style={styles.invoiceMeta}>{text(locale, 'invoiceDue')}: {formatDate(invoice.due_date)}</Text> : null}
                </View>
                <View style={styles.invoiceAmountWrap}>
                  <Text style={styles.invoiceAmount}>{formatMoney(total, invoice.currency)}</Text>
                  <Text style={[styles.invoiceStatus, invoice.status === 'overdue' && styles.invoiceStatusOverdue]}>{text(locale, statusLabel)}</Text>
                </View>
              </Pressable>
              {expanded ? (
                <View style={styles.invoiceDetails}>
                  <Text style={styles.detailHeading}>{text(locale, 'invoiceLines')}</Text>
                  {invoice.lines?.length ? invoice.lines.map((line, index) => (
                    <View key={`${invoice.id}-line-${index}`} style={styles.lineRow}>
                      <View style={styles.lineCopy}>
                        <Text style={styles.lineDescription}>{line.description}</Text>
                        <Text style={styles.invoiceMeta}>{line.quantity} × {formatMoney(line.unit_price_minor, invoice.currency)}</Text>
                      </View>
                      <Text style={styles.lineTotal}>{formatMoney(line.total_minor ?? line.subtotal_minor, invoice.currency)}</Text>
                    </View>
                  )) : <Text style={styles.muted}>{text(locale, 'invoiceNoLineDetails')}</Text>}
                  {relatedCredits.length ? (
                    <View style={styles.creditSection}>
                      <Text style={styles.detailHeading}>{text(locale, 'invoiceCreditNotes')}</Text>
                      {relatedCredits.map(note => (
                        <View key={note.id} style={styles.creditRow}>
                          <Text style={styles.lineDescription}>{note.credit_note_no || text(locale, 'invoiceCreditNotes')}</Text>
                          <Text style={styles.lineTotal}>{formatMoney(note.amount_total_minor ?? note.amount_minor, note.currency)}</Text>
                        </View>
                      ))}
                    </View>
                  ) : null}
                </View>
              ) : null}
            </Card>
          );
        })}
      </View>

      <Text style={styles.gateNote}>{text(locale, 'invoiceActionsUnavailable')}</Text>
      <View style={styles.bottomLink}>
        <Link href="/wallet" asChild><Pressable accessibilityRole="button"><Text style={styles.homeLink}>{text(locale, 'wallet')}</Text></Pressable></Link>
        <Link href="/home" asChild><Pressable accessibilityRole="button"><Text style={styles.homeLink}>{text(locale, 'assistantBackHome')}</Text></Pressable></Link>
      </View>
    </AppScreen>
  );
}

function SummaryValue({ label, value, accent = false }: { label: string; value: string; accent?: boolean }) {
  return (
    <View style={styles.summaryValue}>
      <Text style={styles.summaryLabel}>{label}</Text>
      <Text style={[styles.summaryAmount, accent && styles.summaryAmountAccent]}>{value}</Text>
    </View>
  );
}

const styles = StyleSheet.create({
  titleRow: { flexDirection: 'row', gap: 12, alignItems: 'flex-start' },
  titleCopy: { flex: 1 },
  title: { color: colors.paper, fontSize: 27, lineHeight: 33, fontWeight: '800', letterSpacing: -0.4 },
  subtitle: { color: colors.muted, fontSize: 13, lineHeight: 19, marginTop: 7 },
  refreshButton: { minHeight: 39, justifyContent: 'center', paddingHorizontal: 10, borderWidth: 1, borderColor: colors.line, borderRadius: 12 },
  refreshText: { color: colors.accent, fontSize: 12, fontWeight: '700' },
  muted: { color: colors.muted, fontSize: 12, lineHeight: 18 },
  accountSection: { marginTop: 22 },
  accountList: { gap: 8, marginTop: 10 },
  accountButton: { minHeight: 54, paddingHorizontal: 13, paddingVertical: 10, flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: colors.panel, borderWidth: 1, borderColor: colors.line, borderRadius: 14 },
  accountButtonSelected: { borderColor: colors.accent },
  accountDot: { width: 16, height: 16, borderRadius: 8, borderWidth: 1.5, borderColor: colors.muted },
  accountDotSelected: { borderColor: colors.accent, backgroundColor: colors.accent },
  accountLabel: { color: colors.paper, fontSize: 13, fontWeight: '600', flex: 1 },
  accountHeading: { marginTop: 20, marginBottom: 8 },
  accountName: { color: colors.paper, fontSize: 17, fontWeight: '700' },
  summaryList: { gap: 9, marginTop: 18 },
  summaryCard: { padding: 14 },
  currencyLabel: { color: colors.accent, fontSize: 11, fontWeight: '800', marginBottom: 12 },
  summaryGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 12 },
  summaryValue: { width: '47%', flexGrow: 1 },
  summaryLabel: { color: colors.muted, fontSize: 10, lineHeight: 14 },
  summaryAmount: { color: colors.paper, fontSize: 15, fontWeight: '700', marginTop: 4 },
  summaryAmountAccent: { color: '#FFD39B' },
  sectionHeading: { marginTop: 24, marginBottom: 10 },
  sectionTitle: { color: colors.paper, fontSize: 15, fontWeight: '700' },
  invoiceList: { gap: 9 },
  invoiceCard: { padding: 0, overflow: 'hidden' },
  invoiceButton: { minHeight: 74, padding: 14, flexDirection: 'row', alignItems: 'center', gap: 10 },
  invoiceCopy: { flex: 1 },
  invoiceNumber: { color: colors.paper, fontSize: 14, fontWeight: '700' },
  invoiceMeta: { color: colors.muted, fontSize: 10, marginTop: 4 },
  invoiceAmountWrap: { alignItems: 'flex-end', maxWidth: '45%' },
  invoiceAmount: { color: colors.accent, fontSize: 15, fontWeight: '800' },
  invoiceStatus: { color: colors.muted, fontSize: 10, marginTop: 5 },
  invoiceStatusOverdue: { color: '#FFD39B' },
  invoiceDetails: { paddingHorizontal: 14, paddingBottom: 14, borderTopWidth: 1, borderTopColor: colors.line },
  detailHeading: { color: colors.paper, fontSize: 12, fontWeight: '700', marginTop: 13, marginBottom: 5 },
  lineRow: { paddingVertical: 8, flexDirection: 'row', gap: 10, borderBottomWidth: 1, borderBottomColor: colors.line },
  lineCopy: { flex: 1 },
  lineDescription: { color: colors.paper, fontSize: 11, lineHeight: 16, fontWeight: '600' },
  lineTotal: { color: colors.paper, fontSize: 11, fontWeight: '700', alignSelf: 'center' },
  creditSection: { marginTop: 6 },
  creditRow: { paddingVertical: 8, flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 10, borderBottomWidth: 1, borderBottomColor: colors.line },
  gateNote: { color: colors.muted, backgroundColor: colors.panel, borderRadius: 12, padding: 12, marginTop: 18, fontSize: 11, lineHeight: 17 },
  bottomLink: { alignItems: 'center', gap: 12, marginTop: 22, marginBottom: 8 },
  homeLink: { color: colors.accent, fontSize: 13, fontWeight: '700' },
});

