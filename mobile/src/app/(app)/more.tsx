import { Pressable, ScrollView, StyleSheet, Text, View } from 'react-native';
import { router, type Href } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useAuth } from '../../auth/AuthProvider';
import { colors } from '../../ui/brand';
import { customerMenu, type CustomerAccount } from '../../ui/customer-navigation';

export default function MoreScreen() {
  const { session } = useAuth();
  const el = session?.user.language === 'el';
  const close = () => {
    if (router.canGoBack()) router.back();
    else router.replace('/home');
  };
  return <SafeAreaView edges={['top', 'bottom', 'left', 'right']} style={styles.safe}>
    <View pointerEvents="none" style={styles.glow} />
    <View style={styles.header}>
      <View style={styles.heading}>
        <Text style={styles.eyebrow}>{el ? 'ΛΟΓΑΡΙΑΣΜΟΣ RTEQ' : 'RTEQ ACCOUNT'}</Text>
        <Text style={styles.title}>{el ? 'Περισσότερα' : 'More'}</Text>
        <Text style={styles.subtitle}>{el ? 'Όλα τα υπόλοιπα στον λογαριασμό σας' : 'Everything else in your account'}</Text>
      </View>
      <Pressable testID="customer-more-close" accessibilityRole="button"
        accessibilityLabel={el ? 'Κλείσιμο μενού' : 'Close menu'}
        onPress={close} style={({ pressed }) => [styles.close, pressed && styles.pressed]}>
        <Text accessible={false} style={styles.closeGlyph}>×</Text>
      </Pressable>
    </View>
    <ScrollView style={styles.scroll} contentContainerStyle={styles.grid} showsVerticalScrollIndicator={false}>
      {customerMenu((session?.user ?? {}) as CustomerAccount).map(item =>
        <Pressable key={item.id} testID={'customer-more-' + item.id}
          accessibilityRole="button" accessibilityLabel={el ? item.el : item.en}
          accessibilityHint={el ? 'Άνοιγμα ενότητας' : 'Open section'}
          onPress={() => router.replace(item.href as Href)}
          style={({ pressed }) => [styles.tile, pressed && styles.pressed]}>
          <View style={styles.iconBox}>
            <Text accessible={false} style={styles.icon}>{item.glyph}</Text>
          </View>
          <Text style={styles.label}>{el ? item.el : item.en}</Text>
        </Pressable>)}
    </ScrollView>
  </SafeAreaView>;
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: colors.ink },
  glow: { position: 'absolute', top: -150, right: -100, width: 330, height: 330, borderRadius: 180, backgroundColor: '#26372E', opacity: 0.55 },
  header: { flexDirection: 'row', alignItems: 'flex-start', justifyContent: 'space-between', gap: 12, paddingHorizontal: 20, paddingTop: 16, paddingBottom: 22 },
  heading: { flex: 1, minWidth: 0 },
  eyebrow: { color: colors.accent, fontSize: 10, fontWeight: '800', letterSpacing: 1.8, marginBottom: 8 },
  title: { color: colors.paper, fontSize: 30, lineHeight: 36, fontWeight: '900', letterSpacing: -0.5 },
  subtitle: { color: colors.muted, fontSize: 13, lineHeight: 19, marginTop: 5 },
  close: { width: 46, height: 46, borderRadius: 15, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.panel, alignItems: 'center', justifyContent: 'center' },
  closeGlyph: { color: colors.paper, fontSize: 30, lineHeight: 34, fontWeight: '400', marginTop: -3 },
  scroll: { flex: 1 },
  grid: { flexDirection: 'row', flexWrap: 'wrap', justifyContent: 'space-between', paddingHorizontal: 20, paddingTop: 4, paddingBottom: 28 },
  tile: { width: '48%', aspectRatio: 1, alignItems: 'center', justifyContent: 'center', marginBottom: 14, padding: 12, borderWidth: 1, borderColor: colors.line, borderRadius: 22, backgroundColor: colors.panel },
  iconBox: { width: 66, height: 66, borderRadius: 21, alignItems: 'center', justifyContent: 'center', backgroundColor: colors.panelRaised, borderWidth: 1, borderColor: '#3A4B40', marginBottom: 15 },
  icon: { color: colors.accent, fontSize: 31, lineHeight: 36, fontWeight: '700' },
  label: { color: colors.paper, fontSize: 14, lineHeight: 19, fontWeight: '800', textAlign: 'center' },
  pressed: { opacity: 0.72, transform: [{ scale: 0.98 }] },
});
