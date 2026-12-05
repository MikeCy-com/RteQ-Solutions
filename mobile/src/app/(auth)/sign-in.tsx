import { useState } from 'react';
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  StyleSheet,
  Text,
  View,
} from 'react-native';
import { router } from 'expo-router';

import { useAuth } from '../../auth/AuthProvider';
import { MobileApiError, type MfaChallenge } from '../../auth/api';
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

type Factor = 'authenticator' | 'recovery';

export default function SignInScreen() {
  const { signIn, completeMfa } = useAuth();
  const [locale, setLocale] = useState<Locale>('en');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [challenge, setChallenge] = useState<MfaChallenge | null>(null);
  const [code, setCode] = useState('');
  const [factor, setFactor] = useState<Factor>('authenticator');
  const [remember, setRemember] = useState(false);
  const [rememberDays, setRememberDays] = useState<30 | 60 | 90>(30);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  const switchLocale = () => setLocale(current => current === 'en' ? 'el' : 'en');
  const errorText = (failure: unknown) => {
    if (failure instanceof MobileApiError && failure.code === 'API_NOT_CONFIGURED') return text(locale, 'configError');
    if (failure instanceof MobileApiError && failure.code === 'NETWORK_ERROR') return text(locale, 'offline');
    if (failure instanceof MobileApiError && failure.code === 'INVALID_CREDENTIALS') {
      return locale === 'el'
        ? 'Ελέγξτε τα στοιχεία σας. Η εφαρμογή είναι για πελάτες και εγκεκριμένους συνεργάτες.'
        : 'Check your details. Mobile access is for customers and approved dealers.';
    }
    if (failure instanceof Error) return failure.message;
    return locale === 'el' ? 'Προσπαθήστε ξανά.' : 'Please try again.';
  };

  const submitCredentials = async () => {
    if (!email.trim() || !password) {
      setError(locale === 'el' ? 'Συμπληρώστε email και κωδικό πρόσβασης.' : 'Enter your email and password.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const mfaChallenge = await signIn(email, password);
      setPassword('');
      if (mfaChallenge) {
        setChallenge(mfaChallenge);
        setCode('');
        setRemember(false);
      } else {
        router.replace('/home');
      }
    } catch (failure) {
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  const submitCode = async () => {
    if (!challenge || !code.trim()) {
      setError(locale === 'el' ? 'Πληκτρολογήστε τον κωδικό επαλήθευσης.' : 'Enter your verification code.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      const keepDevice = challenge.remember_device_allowed && remember && factor === 'authenticator';
      await completeMfa(challenge.challenge, code, keepDevice ? rememberDays : null);
      setChallenge(null);
      setCode('');
      router.replace('/home');
    } catch (failure) {
      const expired = failure instanceof MobileApiError && failure.code === 'CHALLENGE_EXPIRED';
      if (expired) setChallenge(null);
      setError(errorText(failure));
    } finally {
      setBusy(false);
    }
  };

  const goBack = () => {
    setChallenge(null);
    setCode('');
    setFactor('authenticator');
    setRemember(false);
    setError('');
  };

  return (
    <AppScreen>
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        <BrandHeader
          eyebrow={text(locale, 'portal')}
          locale={text(locale, 'localeLabel')}
          onToggleLocale={switchLocale}
        />

        <View style={styles.intro}>
          <View style={styles.accentLine} />
          <Text style={styles.headline}>{challenge ? text(locale, 'mfaTitle') : text(locale, 'headline')}</Text>
          <Text style={styles.description}>{challenge ? text(locale, 'mfaIntro') : text(locale, 'intro')}</Text>
        </View>

        <Card style={styles.formCard}>
          {challenge ? (
            <>
              <View style={styles.factorTabs}>
                <FactorButton
                  active={factor === 'authenticator'}
                  label={text(locale, 'authenticator')}
                  onPress={() => { setFactor('authenticator'); setCode(''); setError(''); }}
                />
                {challenge.recovery_available ? (
                  <FactorButton
                    active={factor === 'recovery'}
                    label={text(locale, 'recovery')}
                    onPress={() => { setFactor('recovery'); setCode(''); setRemember(false); setError(''); }}
                  />
                ) : null}
              </View>
              {challenge.enrollment && challenge.secret ? (
                <View style={styles.setupCard}>
                  <Text style={styles.setupText}>{text(locale, 'setupAuthenticator')}</Text>
                  <Text selectable style={styles.setupSecret}>{challenge.secret}</Text>
                </View>
              ) : null}
              <FormField
                autoCapitalize="characters"
                autoComplete="one-time-code"
                autoCorrect={false}
                label={text(locale, 'code')}
                keyboardType={factor === 'authenticator' ? 'number-pad' : 'default'}
                onChangeText={setCode}
                placeholder={factor === 'authenticator' ? '000 000' : 'XXXXXX-XXXXXX-XXXXXX-XXXXXX'}
                returnKeyType="done"
                secureTextEntry={false}
                value={code}
              />

              {challenge.remember_device_allowed && factor === 'authenticator' ? (
                <View style={styles.rememberBlock}>
                  <Pressable
                    accessibilityRole="checkbox"
                    accessibilityState={{ checked: remember }}
                    onPress={() => setRemember(value => !value)}
                    style={styles.rememberToggle}
                  >
                    <View style={[styles.checkbox, remember && styles.checkboxSelected]}>
                      {remember ? <Text style={styles.checkmark}>✓</Text> : null}
                    </View>
                    <Text style={styles.rememberText}>{text(locale, 'remember')}</Text>
                  </Pressable>
                  {remember ? (
                    <View style={styles.durationRow}>
                      <Text style={styles.durationLabel}>{text(locale, 'rememberDays')}</Text>
                      {[30, 60, 90].map(days => (
                        <Pressable
                          accessibilityRole="button"
                          accessibilityState={{ selected: rememberDays === days }}
                          key={days}
                          onPress={() => setRememberDays(days as 30 | 60 | 90)}
                          style={[styles.durationChip, rememberDays === days && styles.durationChipActive]}
                        >
                          <Text style={[styles.durationText, rememberDays === days && styles.durationTextActive]}>
                            {days} {text(locale, 'days')}
                          </Text>
                        </Pressable>
                      ))}
                    </View>
                  ) : null}
                </View>
              ) : null}

              {error ? <ErrorMessage>{error}</ErrorMessage> : null}
              <PrimaryButton
                busy={busy}
                label={busy ? text(locale, 'verifyingCode') : text(locale, 'verify')}
                onPress={() => void submitCode()}
              />
              <QuietButton label={text(locale, 'backToSignIn')} onPress={goBack} />
            </>
          ) : (
            <>
              <FormField
                autoCapitalize="none"
                autoComplete="email"
                autoCorrect={false}
                keyboardType="email-address"
                label={text(locale, 'email')}
                onChangeText={setEmail}
                placeholder="name@company.com"
                returnKeyType="next"
                textContentType="emailAddress"
                value={email}
              />
              <FormField
                autoCapitalize="none"
                autoComplete="current-password"
                autoCorrect={false}
                label={text(locale, 'password')}
                onChangeText={setPassword}
                onSubmitEditing={() => void submitCredentials()}
                placeholder="••••••••••••"
                returnKeyType="go"
                secureTextEntry
                textContentType="password"
                value={password}
              />
              {error ? <ErrorMessage>{error}</ErrorMessage> : null}
              <PrimaryButton
                busy={busy}
                label={busy ? text(locale, 'verifying') : text(locale, 'signIn')}
                onPress={() => void submitCredentials()}
              />
            </>
          )}
        </Card>

        {!challenge ? <Text style={styles.footnote}>{text(locale, 'signInFoot')}</Text> : null}
        {!challenge ? <QuietButton label={locale==='el'?'Σύνδεση προσωπικού POS':'Staff POS sign-in'} onPress={()=>{if(!busy)router.push('/staff-pos');}} /> : null}
        <View style={styles.bottomRule} />
        <Text style={styles.footer}>RTEQ SOLUTIONS · CYPRUS</Text>
      </KeyboardAvoidingView>
    </AppScreen>
  );
}

function FactorButton({ active, label, onPress }: { active: boolean; label: string; onPress: () => void }) {
  return (
    <Pressable
      accessibilityRole="tab"
      accessibilityState={{ selected: active }}
      onPress={onPress}
      style={[styles.factorTab, active && styles.factorTabActive]}
    >
      <Text style={[styles.factorText, active && styles.factorTextActive]}>{label}</Text>
    </Pressable>
  );
}

const styles = StyleSheet.create({
  intro: { marginBottom: 24 },
  accentLine: { width: 42, height: 4, borderRadius: 2, backgroundColor: colors.accent, marginBottom: 17 },
  headline: { color: colors.paper, fontSize: 31, lineHeight: 38, fontWeight: '700', letterSpacing: -0.7 },
  description: { color: colors.muted, fontSize: 14, lineHeight: 21, marginTop: 12, maxWidth: 370 },
  formCard: { padding: 18 },
  factorTabs: { flexDirection: 'row', padding: 4, backgroundColor: '#101714', borderRadius: 14, marginBottom: 20 },
  factorTab: { flex: 1, minHeight: 40, justifyContent: 'center', alignItems: 'center', borderRadius: 11 },
  factorTabActive: { backgroundColor: colors.panelRaised },
  factorText: { color: colors.muted, fontWeight: '600', fontSize: 12 },
  factorTextActive: { color: colors.paper, fontWeight: '700' },
  setupCard: { padding: 13, borderRadius: 13, backgroundColor: '#26332C', marginBottom: 17 },
  setupText: { color: '#DDE3DD', fontSize: 12, lineHeight: 18 },
  setupSecret: { color: colors.accent, fontSize: 15, fontWeight: '800', letterSpacing: 1.1, marginTop: 9 },
  rememberBlock: { marginTop: 3, marginBottom: 11 },
  rememberToggle: { flexDirection: 'row', gap: 11, alignItems: 'center', minHeight: 42 },
  checkbox: { width: 20, height: 20, borderRadius: 6, borderColor: colors.line, borderWidth: 1.5, alignItems: 'center', justifyContent: 'center' },
  checkboxSelected: { backgroundColor: colors.accent, borderColor: colors.accent },
  checkmark: { color: colors.accentInk, fontSize: 13, fontWeight: '900' },
  rememberText: { color: '#DDE3DD', fontSize: 13, fontWeight: '600' },
  durationRow: { flexDirection: 'row', flexWrap: 'wrap', alignItems: 'center', gap: 7, marginTop: 6 },
  durationLabel: { color: colors.muted, fontSize: 11, marginRight: 2 },
  durationChip: { borderRadius: 20, borderColor: colors.line, borderWidth: 1, paddingHorizontal: 10, paddingVertical: 7 },
  durationChipActive: { backgroundColor: colors.accent, borderColor: colors.accent },
  durationText: { color: colors.muted, fontSize: 11, fontWeight: '700' },
  durationTextActive: { color: colors.accentInk },
  footnote: { color: colors.muted, fontSize: 12, lineHeight: 19, textAlign: 'center', marginTop: 18, paddingHorizontal: 12 },
  bottomRule: { height: 1, backgroundColor: '#26332C', marginTop: 35, marginBottom: 17 },
  footer: { color: '#758279', fontSize: 9, fontWeight: '700', letterSpacing: 1.8, textAlign: 'center' },
});
