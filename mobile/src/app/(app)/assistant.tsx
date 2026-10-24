import { useCallback, useEffect, useState } from 'react';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import {
  askMobileAiConversation,
  createMobileAiConversation,
  escalateMobileAiAnswer,
  getMobileAiConversation,
  getMobileAiStatus,
  listMobileAiConversations,
  listMobileAiCustomers,
  proposeMobileAiCorrection,
  type MobileAiConversation,
  type MobileAiConversationSummary,
  type MobileAiCustomer,
  type MobileAiMessage,
  type MobileAiStatus,
} from '../../auth/api';
import { useAuth } from '../../auth/AuthProvider';
import { text, type Locale } from '../../i18n/strings';
import {
  AppScreen,
  BrandHeader,
  Card,
  colors,
  ErrorMessage,
  FormField,
  PrimaryButton,
  QuietButton,
} from '../../ui/brand';

type CorrectionDraft = { title: string; category: string; content: string; reason: string };
type EscalationDraft = { subject: string; description: string; confirmed: boolean };

export default function AssistantScreen() {
  const { session } = useAuth();
  const accessToken = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [status, setStatus] = useState<MobileAiStatus | null>(null);
  const [customers, setCustomers] = useState<MobileAiCustomer[]>([]);
  const [history, setHistory] = useState<MobileAiConversationSummary[]>([]);
  const [selectedCustomerId, setSelectedCustomerId] = useState<string | null | undefined>(undefined);
  const [conversation, setConversation] = useState<MobileAiConversation | null>(null);
  const [question, setQuestion] = useState('');
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [loadingConversationId, setLoadingConversationId] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const [correctionFor, setCorrectionFor] = useState('');
  const [correctionDraft, setCorrectionDraft] = useState<CorrectionDraft>({ title: '', category: 'support', content: '', reason: '' });
  const [submittingCorrection, setSubmittingCorrection] = useState(false);
  const [escalationFor, setEscalationFor] = useState('');
  const [escalationDraft, setEscalationDraft] = useState<EscalationDraft>({ subject: '', description: '', confirmed: false });
  const [creatingTicket, setCreatingTicket] = useState(false);

  const loadOverview = useCallback(async () => {
    if (!accessToken) return;
    setRefreshing(true);
    try {
      const [nextStatus, nextCustomers, nextHistory] = await Promise.all([
        getMobileAiStatus(accessToken),
        listMobileAiCustomers(accessToken),
        listMobileAiConversations(accessToken),
      ]);
      setStatus(nextStatus);
      setCustomers(nextCustomers);
      setHistory(nextHistory);
      setSelectedCustomerId(current => current === undefined ? (nextCustomers.length === 1 ? nextCustomers[0].id : null) : current);
      setError('');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [accessToken, locale]);

  useEffect(() => {
    let active = true;
    if (!accessToken) return () => { active = false; };
    void Promise.all([
      getMobileAiStatus(accessToken),
      listMobileAiCustomers(accessToken),
      listMobileAiConversations(accessToken),
    ]).then(([nextStatus, nextCustomers, nextHistory]) => {
      if (!active) return;
      setStatus(nextStatus);
      setCustomers(nextCustomers);
      setHistory(nextHistory);
      setSelectedCustomerId(current => current === undefined ? (nextCustomers.length === 1 ? nextCustomers[0].id : null) : current);
      setError('');
    }).catch(failure => {
      if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    }).finally(() => {
      if (active) setLoading(false);
    });
    return () => { active = false; };
  }, [accessToken, locale]);

  const startNewConversation = () => {
    if (sending) return;
    setConversation(null);
    setQuestion('');
    setCorrectionFor('');
    setEscalationFor('');
    setError('');
  };

  const chooseCustomer = (customerId: string | null) => {
    if (sending) return;
    setSelectedCustomerId(customerId);
    startNewConversation();
  };

  const openConversation = async (item: MobileAiConversationSummary) => {
    if (!accessToken || loadingConversationId || sending) return;
    setLoadingConversationId(item.id);
    setError('');
    setCorrectionFor('');
    setEscalationFor('');
    try {
      const detail = await getMobileAiConversation(accessToken, item.id);
      setConversation(detail);
      setSelectedCustomerId(detail.customer_id ?? null);
      setQuestion('');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setLoadingConversationId('');
    }
  };

  const askQuestion = async () => {
    const prompt = question.trim();
    if (!accessToken || !status?.enabled || sending) return;
    if (prompt.length < 3) {
      setError(locale === 'el' ? 'Γράψτε μια ερώτηση με τουλάχιστον 3 χαρακτήρες.' : 'Enter a question of at least 3 characters.');
      return;
    }
    setSending(true);
    setError('');
    try {
      let currentConversation = conversation;
      if (!currentConversation) {
        const created = await createMobileAiConversation(accessToken, selectedCustomerId ?? null, locale);
        currentConversation = { ...created, messages: [] };
        setConversation(currentConversation);
      }
      await askMobileAiConversation(accessToken, currentConversation.id, prompt, locale);
      const refreshed = await getMobileAiConversation(accessToken, currentConversation.id);
      setConversation(refreshed);
      setHistory(rows => [
        { ...refreshed, updated_at: new Date().toISOString() },
        ...rows.filter(row => row.id !== refreshed.id),
      ].slice(0, 30));
      setQuestion('');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setSending(false);
    }
  };

  const beginCorrection = (message: MobileAiMessage) => {
    const sourceTitle = message.sources?.[0]?.title ?? '';
    setCorrectionFor(message.id);
    setCorrectionDraft({
      title: sourceTitle,
      category: 'support',
      content: message.answer?.answer ?? message.body,
      reason: '',
    });
    setError('');
  };

  const submitCorrection = async (message: MobileAiMessage) => {
    if (!accessToken || !conversation || submittingCorrection) return;
    const draft = correctionDraft;
    if (draft.title.trim().length < 3 || draft.category.trim().length < 2
        || draft.content.trim().length < 10 || draft.reason.trim().length < 5) {
      setError(locale === 'el' ? 'Συμπληρώστε τίτλο, κατηγορία, διορθωμένες πληροφορίες και αιτιολογία.' : 'Complete the title, category, corrected information, and reason.');
      return;
    }
    setSubmittingCorrection(true);
    setError('');
    try {
      const result = await proposeMobileAiCorrection(accessToken, conversation.id, message.id, {
        ...draft,
        language: message.language ?? locale,
        customer_id: conversation.customer_id ?? null,
      });
      setConversation(current => current ? {
        ...current,
        messages: current.messages.map(row => row.id === message.id ? { ...row, correction_article_id: result.id } : row),
      } : current);
      setCorrectionFor('');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setSubmittingCorrection(false);
    }
  };

  const beginEscalation = (message: MobileAiMessage, previousQuestion: string) => {
    setEscalationFor(message.id);
    setEscalationDraft({
      subject: `${locale === 'el' ? 'Βοήθεια για' : 'Help with'}: ${previousQuestion.slice(0, 150)}`,
      description: `${locale === 'el' ? 'Ερώτηση' : 'Question'}:\n${previousQuestion}\n\n${locale === 'el' ? 'Απάντηση RTEQ AI' : 'RTEQ AI answer'}:\n${message.answer?.answer ?? message.body}`,
      confirmed: false,
    });
    setError('');
  };

  const createSupportTicket = async (message: MobileAiMessage) => {
    if (!accessToken || !message.run_id || creatingTicket) return;
    const subject = escalationDraft.subject.trim();
    const description = escalationDraft.description.trim();
    if (!escalationDraft.confirmed || subject.length < 3 || description.length < 5) {
      setError(locale === 'el' ? 'Ελέγξτε τα στοιχεία και επιβεβαιώστε τη δημιουργία αιτήματος.' : 'Review the details and confirm the support request.');
      return;
    }
    setCreatingTicket(true);
    setError('');
    try {
      const result = await escalateMobileAiAnswer(accessToken, message.run_id, { subject, description });
      setConversation(current => current ? {
        ...current,
        messages: current.messages.map(row => row.id === message.id
          ? { ...row, ticket_id: result.ticket_id, ticket_no: result.ticket_no }
          : row),
      } : current);
      setEscalationFor('');
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally {
      setCreatingTicket(false);
    }
  };

  const contextName = (customerId?: string | null) => {
    if (!customerId) return text(locale, 'assistantKnowledgeOnly');
    const customer = customers.find(row => row.id === customerId);
    return customer?.business_name || customer?.name || customerId;
  };

  const messages = conversation?.messages ?? [];

  return (
    <AppScreen>
      <BrandHeader
        eyebrow={text(locale, 'assistant')}
        locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')}
      />
      <Text style={styles.title}>{text(locale, 'assistantTitle')}</Text>
      <Text style={styles.subtitle}>{text(locale, 'assistantDescription')}</Text>
      <Text style={styles.evidenceNote}>{text(locale, 'assistantEvidenceNote')}</Text>

      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      {loading ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}

      <View style={styles.sectionHeading}>
        <Text style={styles.sectionTitle}>{text(locale, 'assistantContext')}</Text>
        <Text style={styles.modeLabel}>{status?.mode === 'provider' ? 'RTEQ AI' : text(locale, 'assistantKnowledgeOnly')}</Text>
      </View>
      <Card style={styles.contextCard}>
        <ContextButton
          label={text(locale, 'assistantKnowledgeOnly')}
          selected={!selectedCustomerId}
            disabled={sending}
          onPress={() => chooseCustomer(null)}
        />
        {customers.length ? <Text style={styles.contextCaption}>{text(locale, 'assistantAccountContext')}</Text> : null}
        {customers.map(customer => (
          <ContextButton
            key={customer.id}
            label={customer.business_name || customer.name || customer.id}
            selected={selectedCustomerId === customer.id}
            disabled={sending}
            onPress={() => chooseCustomer(customer.id)}
          />
        ))}
      </Card>

      <View style={styles.sectionHeading}>
        <Text style={styles.sectionTitle}>{text(locale, 'assistantRecent')}</Text>
        <Pressable accessibilityRole="button" onPress={() => void loadOverview()} disabled={refreshing}>
          <Text style={styles.actionText}>{refreshing ? '…' : text(locale, 'refresh')}</Text>
        </Pressable>
      </View>
      {history.length ? (
        <View style={styles.historyList}>
          {history.slice(0, 8).map(item => (
            <Pressable
              accessibilityRole="button"
              accessibilityState={{ busy: loadingConversationId === item.id, selected: conversation?.id === item.id }}
              disabled={!!loadingConversationId || sending}
              key={item.id}
              onPress={() => void openConversation(item)}
              style={[styles.historyItem, conversation?.id === item.id && styles.historyItemSelected]}
            >
              <Text numberOfLines={1} style={styles.historyTitle}>{item.title || text(locale, 'assistantNewConversation')}</Text>
              <Text numberOfLines={1} style={styles.historyMeta}>{contextName(item.customer_id)}</Text>
            </Pressable>
          ))}
        </View>
      ) : !loading ? <Text style={styles.muted}>{text(locale, 'assistantNoHistory')}</Text> : null}
      <QuietButton label={text(locale, 'assistantNewConversation')} onPress={startNewConversation} />

      {status && !status.enabled ? <ErrorMessage>{text(locale, 'assistantDisabled')}</ErrorMessage> : null}
      {status?.enabled ? (
        <Card style={styles.chatCard}>
          {conversation ? (
            <View style={styles.activeConversation}>
              <Text style={styles.conversationTitle}>{conversation.title || text(locale, 'assistantNewConversation')}</Text>
              <Text style={styles.contextCaption}>{contextName(conversation.customer_id)}</Text>
            </View>
          ) : null}
          {messages.map((message, index) => {
            if (message.role === 'user') {
              return <View key={message.id} style={styles.userMessage}><Text style={styles.userMessageText}>{message.body}</Text></View>;
            }
            const previousQuestion = [...messages.slice(0, index)].reverse().find(row => row.role === 'user')?.body ?? '';
            return (
              <View key={message.id} style={styles.messageGroup}>
                <Card style={styles.answerCard}>
                  <Text style={styles.answerLabel}>RTEQ AI</Text>
                  {message.status === 'stale' ? (
                    <>
                      <Text style={styles.staleText}>{text(locale, 'assistantStale')}</Text>
                      {message.ticket_id ? (
                        <Link href={{ pathname: '/support/[ticketId]', params: { ticketId: message.ticket_id } }} asChild>
                          <Pressable accessibilityRole="button" style={styles.openTicketButton}>
                            <Text style={styles.openTicketText}>{text(locale, 'assistantOpenTicket')}{message.ticket_no ? ` · ${message.ticket_no}` : ''}</Text>
                          </Pressable>
                        </Link>
                      ) : null}
                    </>
                  ) : (
                    <>
                      <Text selectable style={styles.answerText}>{message.answer?.answer ?? message.body}</Text>
                      {message.answer?.steps?.length ? (
                        <View style={styles.answerSection}>
                          <Text style={styles.answerSectionTitle}>{text(locale, 'assistantSteps')}</Text>
                          {message.answer.steps.map((step, stepIndex) => (
                            <Text key={`${message.id}-step-${stepIndex}`} style={styles.detailText}>{stepIndex + 1}. {step}</Text>
                          ))}
                        </View>
                      ) : null}
                      {message.answer?.missing_information?.length ? (
                        <View style={styles.answerSection}>
                          <Text style={styles.answerSectionTitle}>{text(locale, 'assistantMissing')}</Text>
                          {message.answer.missing_information.map((item, itemIndex) => (
                            <Text key={`${message.id}-missing-${itemIndex}`} style={styles.detailText}>• {item}</Text>
                          ))}
                        </View>
                      ) : null}
                      {message.sources?.length ? (
                        <View style={styles.answerSection}>
                          <Text style={styles.answerSectionTitle}>{text(locale, 'assistantSources')}</Text>
                          {message.sources.map(source => (
                            <View key={source.id} style={styles.sourceRow}>
                              <Text style={styles.sourceTitle}>{source.title}</Text>
                              {source.text ? <Text numberOfLines={5} selectable style={styles.sourceText}>{source.text}</Text> : null}
                            </View>
                          ))}
                        </View>
                      ) : null}
                      {message.correction_article_id ? <Text style={styles.successText}>{text(locale, 'assistantCorrectionReview')}</Text> : null}
                      {message.correction_article_id ? null : message.status === 'complete' && message.sources?.length ? (
                        <>
                          <QuietButton label={text(locale, 'assistantCorrection')} onPress={() => beginCorrection(message)} />
                          {correctionFor === message.id ? (
                            <View style={styles.formPanel}>
                              <Text style={styles.panelHint}>{text(locale, 'assistantCorrectionDraftNote')}</Text>
                              <FormField label={text(locale, 'assistantCorrectionTitle')} value={correctionDraft.title} onChangeText={value => setCorrectionDraft(draft => ({ ...draft, title: value }))} maxLength={200} />
                              <FormField label={text(locale, 'assistantCorrectionCategory')} value={correctionDraft.category} onChangeText={value => setCorrectionDraft(draft => ({ ...draft, category: value }))} maxLength={100} />
                              <FormField label={text(locale, 'assistantCorrectionContent')} value={correctionDraft.content} onChangeText={value => setCorrectionDraft(draft => ({ ...draft, content: value }))} multiline textAlignVertical="top" style={styles.multiline} maxLength={20000} />
                              <FormField label={text(locale, 'assistantCorrectionReason')} value={correctionDraft.reason} onChangeText={value => setCorrectionDraft(draft => ({ ...draft, reason: value }))} multiline textAlignVertical="top" style={styles.multilineShort} maxLength={500} />
                              <PrimaryButton busy={submittingCorrection} label={submittingCorrection ? text(locale, 'assistantSubmittingCorrection') : text(locale, 'assistantSubmitCorrection')} onPress={() => void submitCorrection(message)} />
                              <QuietButton label={text(locale, 'cancel')} onPress={() => setCorrectionFor('')} />
                            </View>
                          ) : null}
                        </>
                      ) : null}
                      {message.ticket_id ? (
                        <View style={styles.ticketPanel}>
                          <Text style={styles.successText}>{text(locale, 'assistantTicketCreated')}: {message.ticket_no || message.ticket_id}</Text>
                          <Link href={{ pathname: '/support/[ticketId]', params: { ticketId: message.ticket_id } }} asChild>
                            <Pressable accessibilityRole="button" style={styles.openTicketButton}>
                              <Text style={styles.openTicketText}>{text(locale, 'assistantOpenTicket')}</Text>
                            </Pressable>
                          </Link>
                        </View>
                      ) : message.can_escalate && message.run_id ? (
                        <>
                          <QuietButton label={text(locale, 'assistantEscalate')} onPress={() => beginEscalation(message, previousQuestion)} />
                          {escalationFor === message.id ? (
                            <View style={styles.formPanel}>
                              <FormField label={text(locale, 'assistantEscalationSubject')} value={escalationDraft.subject} onChangeText={value => setEscalationDraft(draft => ({ ...draft, subject: value }))} maxLength={200} />
                              <FormField label={text(locale, 'assistantEscalationDescription')} value={escalationDraft.description} onChangeText={value => setEscalationDraft(draft => ({ ...draft, description: value }))} multiline textAlignVertical="top" style={styles.multiline} maxLength={5000} />
                              <Pressable
                                accessibilityRole="checkbox"
                                accessibilityState={{ checked: escalationDraft.confirmed }}
                                onPress={() => setEscalationDraft(draft => ({ ...draft, confirmed: !draft.confirmed }))}
                                style={styles.confirmRow}
                              >
                                <View style={[styles.checkbox, escalationDraft.confirmed && styles.checkboxSelected]}>
                                  {escalationDraft.confirmed ? <Text style={styles.checkmark}>✓</Text> : null}
                                </View>
                                <Text style={styles.confirmText}>{text(locale, 'assistantEscalationConfirm')}</Text>
                              </Pressable>
                              <PrimaryButton busy={creatingTicket} disabled={!escalationDraft.confirmed} label={creatingTicket ? text(locale, 'assistantCreatingTicket') : text(locale, 'assistantCreateTicket')} onPress={() => void createSupportTicket(message)} />
                              <QuietButton label={text(locale, 'cancel')} onPress={() => setEscalationFor('')} />
                            </View>
                          ) : null}
                        </>
                      ) : message.answer?.needs_human ? <Text style={styles.muted}>{text(locale, 'assistantEscalationUnavailable')}</Text> : null}
                    </>
                  )}
                </Card>
              </View>
            );
          })}
          <FormField
            label={text(locale, 'assistantQuestionLabel')}
            value={question}
            onChangeText={setQuestion}
            placeholder={text(locale, 'assistantQuestionPlaceholder')}
            multiline
            textAlignVertical="top"
            style={styles.questionInput}
            maxLength={2000}
            editable={!sending}
          />
          <PrimaryButton
            busy={sending}
            disabled={question.trim().length < 3}
            label={sending ? text(locale, 'assistantSending') : text(locale, 'assistantSend')}
            onPress={() => void askQuestion()}
          />
        </Card>
      ) : null}

      <View style={styles.bottomLinks}>
        <Link href="/home" asChild><Pressable accessibilityRole="button"><Text style={styles.actionText}>{text(locale, 'assistantBackHome')}</Text></Pressable></Link>
      </View>
    </AppScreen>
  );
}

function ContextButton({ label, selected, disabled = false, onPress }: { label: string; selected: boolean; disabled?: boolean; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ selected, disabled }}
      disabled={disabled}
      onPress={onPress}
      style={[styles.contextOption, selected && styles.contextOptionSelected, disabled && styles.disabled]}
    >
      <View style={[styles.contextRadio, selected && styles.contextRadioSelected]}>
        {selected ? <View style={styles.contextRadioDot} /> : null}
      </View>
      <Text numberOfLines={2} style={[styles.contextOptionText, selected && styles.contextOptionTextSelected]}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  title: { color: colors.paper, fontSize: 28, lineHeight: 34, fontWeight: '800', letterSpacing: -0.6 },
  subtitle: { color: colors.muted, fontSize: 14, lineHeight: 21, marginTop: 8 },
  evidenceNote: { color: '#CAD7CE', backgroundColor: '#1D2A23', borderRadius: 13, padding: 13, fontSize: 12, lineHeight: 18, marginTop: 13 },
  sectionHeading: { flexDirection: 'row', alignItems: 'center', justifyContent: 'space-between', marginTop: 23, marginBottom: 10 },
  sectionTitle: { color: colors.paper, fontSize: 15, fontWeight: '700' },
  modeLabel: { color: colors.accent, fontSize: 10, fontWeight: '700', maxWidth: '52%', textAlign: 'right' },
  contextCard: { gap: 8, padding: 13 },
  contextCaption: { color: colors.muted, fontSize: 11, marginTop: 5, marginBottom: 2 },
  contextOption: { minHeight: 48, flexDirection: 'row', alignItems: 'center', borderWidth: 1, borderColor: colors.line, borderRadius: 13, paddingHorizontal: 12, gap: 10 },
  contextOptionSelected: { borderColor: colors.accent, backgroundColor: '#202D25' },
  contextRadio: { width: 18, height: 18, borderRadius: 9, borderWidth: 1.5, borderColor: colors.muted, alignItems: 'center', justifyContent: 'center' },
  contextRadioSelected: { borderColor: colors.accent },
  contextRadioDot: { width: 8, height: 8, borderRadius: 4, backgroundColor: colors.accent },
  contextOptionText: { flex: 1, color: colors.muted, fontSize: 13, lineHeight: 18 },
  contextOptionTextSelected: { color: colors.paper, fontWeight: '700' },
  disabled: { opacity: 0.58 },
  historyList: { gap: 7 },
  historyItem: { paddingVertical: 11, paddingHorizontal: 13, borderRadius: 12, backgroundColor: colors.panel, borderWidth: 1, borderColor: colors.line },
  historyItemSelected: { borderColor: colors.accent },
  historyTitle: { color: colors.paper, fontSize: 13, fontWeight: '600' },
  historyMeta: { color: colors.muted, fontSize: 10, marginTop: 3 },
  actionText: { color: colors.accent, fontSize: 13, fontWeight: '700' },
  muted: { color: colors.muted, fontSize: 12, lineHeight: 18, marginVertical: 5 },
  chatCard: { marginTop: 12, padding: 14 },
  activeConversation: { paddingBottom: 12, marginBottom: 13, borderBottomWidth: 1, borderBottomColor: colors.line },
  conversationTitle: { color: colors.paper, fontSize: 14, fontWeight: '700' },
  messageGroup: { marginBottom: 12 },
  userMessage: { alignSelf: 'flex-end', maxWidth: '88%', backgroundColor: '#2B3A2D', borderRadius: 16, paddingVertical: 11, paddingHorizontal: 13, marginBottom: 12 },
  userMessageText: { color: colors.paper, fontSize: 14, lineHeight: 20 },
  answerCard: { padding: 15, backgroundColor: colors.panelRaised },
  answerLabel: { color: colors.accent, fontSize: 10, fontWeight: '800', letterSpacing: 1.2, marginBottom: 9 },
  answerText: { color: colors.paper, fontSize: 14, lineHeight: 21 },
  answerSection: { marginTop: 17, paddingTop: 13, borderTopWidth: 1, borderTopColor: colors.line },
  answerSectionTitle: { color: '#DDE3DD', fontSize: 11, fontWeight: '800', letterSpacing: 0.7, marginBottom: 8 },
  detailText: { color: '#C4CEC7', fontSize: 12, lineHeight: 18, marginBottom: 6 },
  sourceRow: { borderLeftWidth: 2, borderLeftColor: colors.accent, paddingLeft: 9, marginBottom: 11 },
  sourceTitle: { color: colors.paper, fontSize: 12, fontWeight: '700', lineHeight: 17 },
  sourceText: { color: colors.muted, fontSize: 11, lineHeight: 16, marginTop: 4 },
  staleText: { color: colors.danger, fontSize: 13, lineHeight: 19 },
  formPanel: { marginTop: 10, padding: 12, borderWidth: 1, borderColor: colors.line, borderRadius: 15, backgroundColor: '#141C18' },
  panelHint: { color: colors.muted, fontSize: 11, lineHeight: 16, marginBottom: 12 },
  multiline: { minHeight: 120, paddingTop: 12, textAlignVertical: 'top' },
  multilineShort: { minHeight: 78, paddingTop: 12, textAlignVertical: 'top' },
  questionInput: { minHeight: 100, paddingTop: 13, textAlignVertical: 'top' },
  successText: { color: colors.good, fontSize: 12, lineHeight: 18, marginTop: 10 },
  confirmRow: { flexDirection: 'row', alignItems: 'flex-start', gap: 10, marginBottom: 9, paddingVertical: 8 },
  checkbox: { width: 20, height: 20, borderWidth: 1.5, borderColor: colors.muted, borderRadius: 5, alignItems: 'center', justifyContent: 'center', marginTop: 1 },
  checkboxSelected: { borderColor: colors.accent, backgroundColor: colors.accent },
  checkmark: { color: colors.accentInk, fontSize: 13, fontWeight: '900' },
  confirmText: { flex: 1, color: colors.paper, fontSize: 12, lineHeight: 18 },
  ticketPanel: { marginTop: 12, paddingTop: 10, borderTopWidth: 1, borderTopColor: colors.line },
  openTicketButton: { minHeight: 42, borderWidth: 1, borderColor: colors.accent, borderRadius: 12, alignItems: 'center', justifyContent: 'center', marginTop: 10, paddingHorizontal: 12 },
  openTicketText: { color: colors.accent, fontSize: 13, fontWeight: '700' },
  bottomLinks: { alignItems: 'center', marginTop: 20, marginBottom: 10 },
});

