import { useContext, type PropsWithChildren, type ReactNode } from 'react';
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
  type TextInputProps,
} from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import { CustomerChromeContext } from './customer-chrome-context';

export const colors = {
  ink: '#101714',
  panel: '#18211D',
  panelRaised: '#202B26',
  line: '#34423B',
  paper: '#F5F6F2',
  muted: '#A8B4AC',
  accent: '#D9F36A',
  accentInk: '#14200D',
  danger: '#FFB6A9',
  good: '#A7E3C0',
};

export function AppScreen({ children, scroll = true }: PropsWithChildren<{ scroll?: boolean }>) {
  const customerChrome = useContext(CustomerChromeContext);
  return (
    <SafeAreaView style={styles.safe} edges={customerChrome ? ['left', 'right'] : ['top', 'bottom', 'left', 'right']}>
      <View pointerEvents="none" style={styles.topGlow} />
      {scroll ? (
        <ScrollView contentContainerStyle={styles.content} keyboardShouldPersistTaps="handled">
          {children}
        </ScrollView>
      ) : (
        <View style={[styles.content, styles.fixedContent]}>{children}</View>
      )}
    </SafeAreaView>
  );
}

export function BrandHeader({
  eyebrow,
  locale,
  onToggleLocale,
}: {
  eyebrow: string;
  locale?: string;
  onToggleLocale?: () => void;
}) {
  const customerChrome = useContext(CustomerChromeContext);
  return (
    <View style={[styles.header, customerChrome && styles.customerHeader]}>
      {!customerChrome && <View style={styles.brandRow}>
        <View style={styles.brandTile}>
          <Text style={styles.brandLetter}>R</Text>
        </View>
        <View>
          <Text style={styles.brandName}>RTEQ</Text>
          <Text style={styles.brandCaption}>SOLUTIONS</Text>
        </View>
      </View>}
      {locale && onToggleLocale ? (
        <Pressable accessibilityRole="button" onPress={onToggleLocale} style={styles.localeButton}>
          <Text style={styles.localeText}>{locale}</Text>
        </Pressable>
      ) : null}
      <Text style={[styles.eyebrow, customerChrome && styles.customerEyebrow]}>{eyebrow}</Text>
    </View>
  );
}

export function FormField({ label, style, ...props }: TextInputProps & { label: string }) {
  return (
    <View style={styles.fieldWrap}>
      <Text style={styles.fieldLabel}>{label}</Text>
      <TextInput
        placeholderTextColor="#758279"
        selectionColor={colors.accent}
        style={[styles.field, style]}
        {...props}
      />
    </View>
  );
}

export function PrimaryButton({
  label,
  onPress,
  busy = false,
  disabled = false,
}: {
  label: string;
  onPress: () => void;
  busy?: boolean;
  disabled?: boolean;
}) {
  return (
    <Pressable
      accessibilityRole="button"
      accessibilityState={{ disabled: disabled || busy, busy }}
      disabled={disabled || busy}
      onPress={onPress}
      style={({ pressed }) => [styles.primaryButton, (pressed || busy || disabled) && styles.buttonDim]}
    >
      {busy ? <ActivityIndicator color={colors.accentInk} /> : <Text style={styles.primaryText}>{label}</Text>}
    </Pressable>
  );
}

export function QuietButton({ label, onPress, trailing }: { label: string; onPress: () => void; trailing?: ReactNode }) {
  return (
    <Pressable accessibilityRole="button" onPress={onPress} style={styles.quietButton}>
      <Text style={styles.quietText}>{label}</Text>
      {trailing}
    </Pressable>
  );
}

export function Card({ children, style }: PropsWithChildren<{ style?: object }>) {
  return <View style={[styles.card, style]}>{children}</View>;
}

export function ErrorMessage({ children }: PropsWithChildren) {
  return <Text accessibilityRole="alert" style={styles.error}>{children}</Text>;
}

export function DividerLabel({ children }: PropsWithChildren) {
  return (
    <View style={styles.dividerRow}>
      <View style={styles.dividerLine} />
      <Text style={styles.dividerText}>{children}</Text>
      <View style={styles.dividerLine} />
    </View>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.ink },
  topGlow: {
    position: 'absolute',
    top: -145,
    right: -100,
    width: 340,
    height: 340,
    borderRadius: 200,
    backgroundColor: '#26372E',
    opacity: 0.55,
  },
  content: {
    flexGrow: 1,
    paddingHorizontal: 24,
    paddingTop: 16,
    paddingBottom: 32,
    maxWidth: 620,
    width: '100%',
    alignSelf: 'center',
  },
  fixedContent: { flex: 1 },
  header: { minHeight: 104, flexDirection: 'row', alignItems: 'center', marginBottom: 25 },
  customerHeader: { minHeight: 44, marginBottom: 16 },
  customerEyebrow: { marginLeft: 0, textAlign: 'left', maxWidth: '75%' },
  brandRow: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  brandTile: {
    height: 44,
    width: 44,
    borderRadius: 14,
    backgroundColor: colors.accent,
    alignItems: 'center',
    justifyContent: 'center',
  },
  brandLetter: { color: colors.accentInk, fontSize: 26, lineHeight: 30, fontWeight: '900', letterSpacing: -2 },
  brandName: { color: colors.paper, fontWeight: '800', fontSize: 18, letterSpacing: 1.7 },
  brandCaption: { color: colors.muted, fontSize: 8, fontWeight: '700', letterSpacing: 2.3, marginTop: 1 },
  eyebrow: { color: colors.muted, fontSize: 10, fontWeight: '700', letterSpacing: 1.6, marginLeft: 'auto', maxWidth: '47%', textAlign: 'right' },
  localeButton: { position: 'absolute', right: 0, top: 0, paddingHorizontal: 11, paddingVertical: 7, minHeight: 44, justifyContent: 'center', borderWidth: 1, borderColor: colors.line, borderRadius: 20 },
  localeText: { color: colors.paper, fontSize: 11, fontWeight: '800', letterSpacing: 0.7 },
  fieldWrap: { marginBottom: 16 },
  fieldLabel: { color: '#DDE3DD', fontSize: 13, fontWeight: '600', marginBottom: 8 },
  field: {
    borderWidth: 1,
    borderColor: colors.line,
    borderRadius: 14,
    minHeight: 54,
    backgroundColor: '#121A16',
    color: colors.paper,
    paddingHorizontal: 15,
    fontSize: 16,
  },
  primaryButton: { minHeight: 54, borderRadius: 15, backgroundColor: colors.accent, justifyContent: 'center', alignItems: 'center', paddingHorizontal: 20, marginTop: 7 },
  primaryText: { color: colors.accentInk, fontSize: 15, fontWeight: '800', letterSpacing: 0.15 },
  buttonDim: { opacity: 0.68 },
  quietButton: { minHeight: 48, alignItems: 'center', justifyContent: 'center', flexDirection: 'row', gap: 8 },
  quietText: { color: colors.muted, fontSize: 14, fontWeight: '600' },
  card: { borderWidth: 1, borderColor: colors.line, backgroundColor: colors.panel, borderRadius: 22, padding: 20 },
  error: { color: colors.danger, fontSize: 13, lineHeight: 19, marginTop: 12 },
  dividerRow: { flexDirection: 'row', alignItems: 'center', gap: 12, marginVertical: 20 },
  dividerLine: { height: 1, backgroundColor: colors.line, flex: 1 },
  dividerText: { color: colors.muted, fontSize: 11, letterSpacing: 1.2, fontWeight: '700' },
});
