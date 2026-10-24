import { useEffect, useRef, useState } from 'react';
import { Link, useRouter } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import {
  createMobileSupportTicket,
  getMobileSupportTicketOptions,
  listMobileSupportAccounts,
  newMobileRequestKey,
  type MobileSupportAccount,
  type MobileSupportTicket,
  type MobileSupportTicketOptions,
} from '../../../auth/api';
import { useAuth } from '../../../auth/AuthProvider';
import { text, type Locale } from '../../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage, FormField, PrimaryButton } from '../../../ui/brand';

const categories: { value: MobileSupportTicket['category']; label: 'ticketCategoryTechnical' | 'ticketCategorySales' }[] = [
  { value: 'technical', label: 'ticketCategoryTechnical' },
  { value: 'sales', label: 'ticketCategorySales' },
];

const priorities: { value: MobileSupportTicket['priority']; label: 'ticketPriorityNormal' | 'ticketPriorityHigh' | 'ticketPriorityUrgent' }[] = [
  { value: 'normal', label: 'ticketPriorityNormal' },
  { value: 'high', label: 'ticketPriorityHigh' },
  { value: 'urgent', label: 'ticketPriorityUrgent' },
];

function accountName(account: MobileSupportAccount) {
  return account.business_name || account.name || account.id;
}

function vehicleName(vehicle: MobileSupportTicketOptions['vehicles'][number]) {
  return [vehicle.year, vehicle.make, vehicle.model, vehicle.engine].filter(Boolean).join(' ');
}

function toolName(tool: MobileSupportTicketOptions['tools'][number]) {
  return [tool.name, tool.brand, tool.sku].filter(Boolean).join(' · ') || tool.id;
}

export default function NewSupportTicketScreen() {
  const router = useRouter();
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [accounts, setAccounts] = useState<MobileSupportAccount[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState('');
  const [options, setOptions] = useState<MobileSupportTicketOptions>({ vehicles: [], tools: [] });
  const [selectedVehicleId, setSelectedVehicleId] = useState<string | null>(null);
  const [selectedToolId, setSelectedToolId] = useState<string | null>(null);
  const [category, setCategory] = useState<MobileSupportTicket['category']>('technical');
  const [priority, setPriority] = useState<MobileSupportTicket['priority']>('normal');
  const [subject, setSubject] = useState('');
  const [description, setDescription] = useState('');
  const [loadingAccounts, setLoadingAccounts] = useState(true);
  const [loadingOptions, setLoadingOptions] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const pendingRequest = useRef<{ fingerprint: string; key: string } | null>(null);
  const localeRef = useRef<Locale>(session?.user.language ?? 'en');

  useEffect(() => {
    let active = true;
    if (!accessToken) return () => { active = false; };
    void listMobileSupportAccounts(accessToken)
      .then(rows => {
        if (!active) return;
        setAccounts(rows);
        const nextId = rows.length === 1 ? rows[0].id : '';
        setSelectedAccountId(nextId);
        if (nextId) setLoadingOptions(true);
        setError('');
      })
      .catch(failure => { if (active) setError(failure instanceof Error ? failure.message : text(localeRef.current, 'offline')); })
      .finally(() => { if (active) setLoadingAccounts(false); });
    return () => { active = false; };
  }, [accessToken]);

  useEffect(() => {
    let active = true;
    if (!accessToken || !selectedAccountId) {
      return () => { active = false; };
    }
    void getMobileSupportTicketOptions(accessToken, selectedAccountId)
      .then(value => { if (active) { setOptions(value); setError(''); } })
      .catch(failure => { if (active) setError(failure instanceof Error ? failure.message : text(localeRef.current, 'offline')); })
      .finally(() => { if (active) setLoadingOptions(false); });
    return () => { active = false; };
  }, [accessToken, selectedAccountId]);

  const selectedAccount = accounts.find(account => account.id === selectedAccountId);
  const canSubmit = !!selectedAccountId && subject.trim().length >= 3 && description.trim().length >= 5
    && !loadingAccounts && !loadingOptions;

  const chooseAccount = (id: string) => {
    setSelectedVehicleId(null);
    setSelectedToolId(null);
    setOptions({ vehicles: [], tools: [] });
    setLoadingOptions(true);
    setSelectedAccountId(id);
  };

  const submit = async () => {
    if (!accessToken || !selectedAccountId || !canSubmit || sending) return;
    const requestBody = {
      customer_id: selectedAccountId,
      subject: subject.trim(),
      description: description.trim(),
      category,
      priority,
      vehicle_id: selectedVehicleId,
      tool_id: selectedToolId,
    };
    const fingerprint = JSON.stringify(requestBody);
    if (!pendingRequest.current || pendingRequest.current.fingerprint !== fingerprint) {
      pendingRequest.current = { fingerprint, key: newMobileRequestKey() };
    }
    setSending(true);
    setError('');
    try {
      const ticket = await createMobileSupportTicket(accessToken, requestBody, pendingRequest.current.key);
      pendingRequest.current = null;
      router.replace({ pathname: '/support/[ticketId]', params: { ticketId: ticket.id } });
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setSending(false);
    }
  };

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'support')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => {
          const next = locale === 'el' ? 'en' : 'el';
          localeRef.current = next;
          setLocale(next);
        }}
      />
      <Link href="/support" asChild>
        <Pressable accessibilityRole="button" style={styles.backLink}>
          <Text style={styles.backText}>‹ {text(locale, 'backToSupport')}</Text>
        </Pressable>
      </Link>
      <Text accessibilityRole="header" style={styles.title}>{text(locale, 'supportTicketTitle')}</Text>
      <Text style={styles.subtitle}>{text(locale, 'supportTicketIntro')}</Text>
      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      {loadingAccounts ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loadingAccounts && accounts.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'supportAccountsNone')}</Text></Card> : null}

      {accounts.length > 1 ? (
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{text(locale, 'supportChooseAccount')}</Text>
          <View style={styles.choiceList}>
            {accounts.map(account => (
              <Choice key={account.id} label={accountName(account)} selected={selectedAccountId === account.id}
                onPress={() => chooseAccount(account.id)} />
            ))}
          </View>
        </View>
      ) : selectedAccount ? <View style={styles.accountHeading}><Text style={styles.accountName}>{accountName(selectedAccount)}</Text></View> : null}

      {selectedAccountId ? <>
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{text(locale, 'supportCategory')}</Text>
          <View style={styles.choiceRow}>
            {categories.map(option => <Choice key={option.value} label={text(locale, option.label)} selected={category === option.value}
              onPress={() => setCategory(option.value)} compact />)}
          </View>
          {category === 'technical' ? <Text style={styles.hint}>{text(locale, 'supportTechnicalGate')}</Text> : null}
        </View>

        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{text(locale, 'supportPriority')}</Text>
          <View style={styles.choiceRow}>
            {priorities.map(option => <Choice key={option.value} label={text(locale, option.label)} selected={priority === option.value}
              onPress={() => setPriority(option.value)} compact />)}
          </View>
        </View>

        <FormField label={text(locale, 'supportTicketSubject')} value={subject} onChangeText={setSubject} maxLength={200} />
        <FormField label={text(locale, 'supportTicketDescription')} value={description} onChangeText={setDescription}
          multiline maxLength={5000} textAlignVertical="top" style={styles.description} />

        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{text(locale, 'supportVehicle')}</Text>
          {loadingOptions ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : options.vehicles.length ? (
            <View style={styles.choiceList}>
              <Choice label={text(locale, 'supportNoVehicle')} selected={!selectedVehicleId} onPress={() => setSelectedVehicleId(null)} />
              {options.vehicles.map(vehicle => <Choice key={vehicle.id} label={vehicleName(vehicle) || vehicle.id}
                selected={selectedVehicleId === vehicle.id} onPress={() => setSelectedVehicleId(vehicle.id)} />)}
            </View>
          ) : <Text style={styles.muted}>{text(locale, 'supportNoVehicles')}</Text>}
        </View>

        <View style={styles.section}>
          <Text style={styles.sectionTitle}>{text(locale, 'supportTool')}</Text>
          {loadingOptions ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : options.tools.length ? (
            <View style={styles.choiceList}>
              <Choice label={text(locale, 'supportNoTool')} selected={!selectedToolId} onPress={() => setSelectedToolId(null)} />
              {options.tools.map(tool => <Choice key={tool.id} label={toolName(tool)} selected={selectedToolId === tool.id}
                onPress={() => setSelectedToolId(tool.id)} />)}
            </View>
          ) : <Text style={styles.muted}>{text(locale, 'supportNoTools')}</Text>}
        </View>
        <PrimaryButton busy={sending} disabled={!canSubmit} label={sending ? text(locale, 'supportSubmitting') : text(locale, 'supportSubmit')} onPress={() => void submit()} />
      </> : null}
    </AppScreen>
  );
}

function Choice({ label, selected, onPress, compact = false }: { label: string; selected: boolean; onPress: () => void; compact?: boolean }) {
  return (
    <Pressable accessibilityRole="button" accessibilityState={{ selected }} onPress={onPress}
      style={[styles.choice, compact && styles.choiceCompact, selected && styles.choiceSelected]}>
      <Text style={[styles.choiceText, selected && styles.choiceTextSelected]} numberOfLines={2}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  backLink: { paddingVertical: 10, marginBottom: 8 },
  backText: { color: colors.accent, fontSize: 13, fontWeight: '700' },
  title: { color: colors.paper, fontSize: 24, lineHeight: 31, fontWeight: '800', marginTop: 6 },
  subtitle: { color: colors.muted, fontSize: 13, lineHeight: 20, marginTop: 7, marginBottom: 10 },
  accountHeading: { paddingVertical: 12 },
  accountName: { color: colors.accent, fontSize: 15, fontWeight: '800' },
  section: { marginTop: 18, marginBottom: 5 },
  sectionTitle: { color: colors.paper, fontSize: 14, fontWeight: '800', marginBottom: 10 },
  choiceList: { gap: 8 },
  choiceRow: { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  choice: { minHeight: 46, borderWidth: 1, borderColor: colors.line, borderRadius: 13, backgroundColor: colors.panel,
    paddingHorizontal: 13, paddingVertical: 10, justifyContent: 'center' },
  choiceCompact: { minHeight: 42, flexGrow: 1, alignItems: 'center' },
  choiceSelected: { borderColor: colors.accent, backgroundColor: '#26352C' },
  choiceText: { color: colors.muted, fontSize: 13, fontWeight: '600' },
  choiceTextSelected: { color: colors.accent, fontWeight: '800' },
  hint: { color: colors.muted, fontSize: 12, lineHeight: 18, marginTop: 9 },
  description: { minHeight: 130, paddingTop: 14 },
  muted: { color: colors.muted, fontSize: 13, lineHeight: 20 },
});

