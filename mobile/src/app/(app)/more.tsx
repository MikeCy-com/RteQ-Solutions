import { Pressable, StyleSheet, Text, View } from 'react-native';
import { router, type Href } from 'expo-router';
import { useAuth } from '../../auth/AuthProvider';
import { AppScreen, BrandHeader, colors } from '../../ui/brand';
import { customerMenu, type CustomerAccount } from '../../ui/customer-navigation';

export default function MoreScreen() {
  const { session } = useAuth();
  const el = session?.user.language === 'el';
  return <AppScreen>
    <BrandHeader eyebrow={el ? 'ΠΕΡΙΣΣΟΤΕΡΑ' : 'MORE'} />
    <Text style={styles.title}>{el ? 'Όλα στον λογαριασμό σας' : 'Everything in your account'}</Text>
    <View style={styles.list}>{customerMenu((session?.user ?? {}) as CustomerAccount).map(item =>
      <Pressable key={item.id} testID={'customer-more-' + item.id} accessibilityRole="button"
        onPress={() => router.navigate(item.href as Href)} style={styles.row}>
        <Text accessible={false} style={styles.icon}>{item.glyph}</Text>
        <Text style={styles.label}>{el ? item.el : item.en}</Text>
        <Text accessible={false} style={styles.arrow}>›</Text>
      </Pressable>)}</View>
  </AppScreen>;
}
const styles = StyleSheet.create({
  title: { color: colors.paper, fontWeight: '800', fontSize: 24, marginBottom: 22 },
  list: { gap: 10 },
  row: { minHeight: 64, flexDirection: 'row', alignItems: 'center', paddingHorizontal: 16, gap: 14, backgroundColor: colors.panel, borderWidth: 1, borderColor: colors.line, borderRadius: 16 },
  icon: { color: colors.accent, fontSize: 23, width: 26, textAlign: 'center' },
  label: { flex: 1, color: colors.paper, fontSize: 15, fontWeight: '600' },
  arrow: { color: colors.muted, fontSize: 24 },
});
