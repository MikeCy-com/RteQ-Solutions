import { useEffect, useState } from 'react';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import {
  getMobileWalletFinance,
  listMobileWalletAccounts,
  type MobileFinanceWallet,
  type MobileWalletAccount,
  type MobileWalletLedgerEntry,
} from '../../auth/api';
import { useAuth } from '../../auth/AuthProvider';
import { text, type Locale, type MessageKey } from '../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage } from '../../ui/brand';

const entryLabels: Record<string, MessageKey> = {
  credit: 'walletEntryCredit',
  debit: 'walletEntryDebit',
  refund: 'walletEntryRefund',
  hold: 'walletEntryHold',
  release: 'walletEntryRelease',
  adjustment: 'walletEntryAdjustment',
};

export default function WalletScreen() {
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [accounts, setAccounts] = useState<MobileWalletAccount[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState('');
  const [wallet, setWallet] = useState<MobileFinanceWallet | null>(null);
  const [entries, setEntries] = useState<MobileWalletLedgerEntry[]>([]);
  const [loadingAccounts, setLoadingAccounts] = useState(true);
  const [loadingWallet, setLoadingWallet] = useState(true);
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
      if (rows.length !== 1) setLoadingWallet(false);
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
      setWallet(result.wallet);
      setEntries(result.wallet_entries ?? []);
      setError('');
    }).catch(failure => {
      if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    }).finally(() => {
      if (active) {
        setLoadingWallet(false);
        setRefreshing(false);
      }
    });
    return () => { active = false; };
  }, [accessToken, locale, reloadVersion, selectedAccountId]);

  const chooseAccount = (id: string) => {
    setSelectedAccountId(id);
    setWallet(null);
    setEntries([]);
    setLoadingWallet(true);
    setError('');
  };

  const refresh = () => {
    if (!selectedAccountId || refreshing) return;
    setRefreshing(true);
    setLoadingWallet(true);
    setReloadVersion(value => value + 1);
  };

  const selectedAccount = accounts.find(account => account.id === selectedAccountId);
  const formatTokens = (amount: number | null) => amount === null
    ? '—'
    : amount.toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB');
  const stat = (label: string, value: number | null, accent = false) => (
    <View key={label} style={[styles.statCard, accent && styles.statCardAccent]}>
      <Text style={styles.statLabel}>{label}</Text>
      <Text style={[styles.statValue, accent && styles.statValueAccent]}>{formatTokens(value)}</Text>
      <Text style={styles.statUnit}>{locale === 'el' ? 'μονάδες' : 'tokens'}</Text>
    </View>
  );

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'wallet')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <View style={styles.titleRow}>
        <View style={styles.titleCopy}>
          <Text style={styles.title}>{text(locale, 'wallet')}</Text>
          <Text style={styles.subtitle}>{text(locale, 'walletIntro')}</Text>
        </View>
        <Pressable accessibilityRole="button" onPress={refresh} disabled={!selectedAccountId || refreshing} style={styles.refreshButton}>
          <Text style={styles.refreshText}>{refreshing ? '…' : text(locale, 'refresh')}</Text>
        </Pressable>
      </View>

      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      {loadingAccounts ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loadingAccounts && accounts.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'walletNoAccounts')}</Text></Card> : null}

      {accounts.length > 1 ? (
        <View style={styles.accountSection}>
          <Text style={styles.sectionTitle}>{text(locale, 'walletChooseAccount')}</Text>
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
                <View style={styles.accountLabelWrap}>
                  <Text numberOfLines={2} style={styles.accountLabel}>{account.business_name || account.name || account.id}</Text>
                  {account.wallet_enabled === false ? <Text style={styles.accountMeta}>{text(locale, 'walletDisabled')}</Text> : null}
                </View>
              </Pressable>
            ))}
          </View>
        </View>
      ) : selectedAccount ? (
        <View style={styles.accountHeading}><Text style={styles.accountName}>{selectedAccount.business_name || selectedAccount.name || selectedAccount.id}</Text></View>
      ) : null}

      {loadingWallet && selectedAccountId ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {wallet ? (
        <>
          {wallet.reconciliation_required ? <Text style={styles.reconciliation}>{text(locale, 'walletReconciliation')}</Text> : null}
          <View style={styles.statsGrid}>
            {stat(text(locale, 'walletAvailable'), wallet.available, true)}
            {stat(text(locale, 'walletReserved'), wallet.reserved)}
            {stat(text(locale, 'walletBalance'), wallet.current_balance)}
            {stat(text(locale, 'walletCredited'), wallet.credited)}
            {stat(text(locale, 'walletSpent'), wallet.spent)}
            {stat(text(locale, 'walletRefunded'), wallet.refunded)}
          </View>
          <Text style={styles.conversion}>{text(locale, 'walletConversion')}: €{wallet.conversion_rate} = {wallet.conversion_rate} {locale === 'el' ? 'μονάδες' : 'tokens'}</Text>
          <Text style={styles.readOnly}>{text(locale, 'walletReadOnly')}</Text>
          <View style={styles.sectionHeading}>
            <Text style={styles.sectionTitle}>{text(locale, 'walletHistory')}</Text>
          </View>
          {entries.length ? (
            <View style={styles.entryList}>
              {entries.map(entry => (
                <Card key={entry.id} style={styles.entryCard}>
                  <View style={styles.entryTop}>
                    <Text style={styles.entryType}>{text(locale, entryLabels[entry.type] ?? 'walletEntryAdjustment')}</Text>
                    <Text style={styles.entryAmount}>{formatTokens(entry.amount_tokens)}</Text>
                  </View>
                  <Text style={styles.entryMeta}>{new Date(entry.created_at).toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB')}</Text>
                  {entry.reference_id ? <Text style={styles.entryReference}>{entry.reference_id}</Text> : null}
                </Card>
              ))}
            </View>
          ) : <Card><Text style={styles.muted}>{text(locale, 'walletNoEntries')}</Text></Card>}
        </>
      ) : null}

      <View style={styles.bottomLink}>
        <Link href="/invoices" asChild><Pressable accessibilityRole="button"><Text style={styles.homeLink}>{text(locale, 'invoices')}</Text></Pressable></Link>
        <Link href="/home" asChild><Pressable accessibilityRole="button"><Text style={styles.homeLink}>{text(locale, 'assistantBackHome')}</Text></Pressable></Link>
      </View>
    </AppScreen>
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
  sectionHeading: { marginTop: 24, marginBottom: 10 },
  sectionTitle: { color: colors.paper, fontSize: 15, fontWeight: '700' },
  accountList: { gap: 8, marginTop: 10 },
  accountButton: { minHeight: 54, paddingHorizontal: 13, paddingVertical: 10, flexDirection: 'row', alignItems: 'center', gap: 10, backgroundColor: colors.panel, borderWidth: 1, borderColor: colors.line, borderRadius: 14 },
  accountButtonSelected: { borderColor: colors.accent },
  accountDot: { width: 16, height: 16, borderRadius: 8, borderWidth: 1.5, borderColor: colors.muted },
  accountDotSelected: { borderColor: colors.accent, backgroundColor: colors.accent },
  accountLabelWrap: { flex: 1 },
  accountLabel: { color: colors.paper, fontSize: 13, fontWeight: '600' },
  accountMeta: { color: colors.muted, fontSize: 10, lineHeight: 14, marginTop: 3 },
  accountHeading: { marginTop: 20, marginBottom: 8 },
  accountName: { color: colors.paper, fontSize: 17, fontWeight: '700' },
  reconciliation: { color: '#FFE1A6', backgroundColor: '#322B1C', borderRadius: 12, padding: 12, marginTop: 17, fontSize: 12, lineHeight: 18 },
  statsGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 9, marginTop: 18 },
  statCard: { width: '47%', minHeight: 96, flexGrow: 1, padding: 14, backgroundColor: colors.panel, borderWidth: 1, borderColor: colors.line, borderRadius: 16 },
  statCardAccent: { borderColor: '#647638', backgroundColor: '#20291D' },
  statLabel: { color: colors.muted, fontSize: 11, fontWeight: '600' },
  statValue: { color: colors.paper, fontSize: 24, fontWeight: '800', marginTop: 9 },
  statValueAccent: { color: colors.accent },
  statUnit: { color: colors.muted, fontSize: 10, marginTop: 3 },
  conversion: { color: colors.muted, fontSize: 11, marginTop: 13 },
  readOnly: { color: '#C8D1CB', backgroundColor: '#1B2620', borderRadius: 12, padding: 12, marginTop: 12, fontSize: 11, lineHeight: 17 },
  entryList: { gap: 8 },
  entryCard: { padding: 14 },
  entryTop: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', gap: 8 },
  entryType: { color: colors.paper, fontSize: 13, fontWeight: '700', flex: 1 },
  entryAmount: { color: colors.accent, fontSize: 15, fontWeight: '800' },
  entryMeta: { color: colors.muted, fontSize: 10, marginTop: 7 },
  entryReference: { color: '#C8D1CB', fontSize: 11, marginTop: 5 },
  bottomLink: { alignItems: 'center', marginTop: 24, marginBottom: 8 },
  homeLink: { color: colors.accent, fontSize: 13, fontWeight: '700' },
});

