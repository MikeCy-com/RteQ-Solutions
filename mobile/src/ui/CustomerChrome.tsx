import { useEffect, useState, type PropsWithChildren } from 'react';
import { Keyboard, Pressable, StyleSheet, Text, View } from 'react-native';
import { router, usePathname, type Href } from 'expo-router';
import { SafeAreaView } from 'react-native-safe-area-context';
import { useAuth } from '../auth/AuthProvider';
import { colors } from './brand';
import { CustomerChromeContext } from './customer-chrome-context';
import { customerTabs, selectedCustomerTab, type CustomerAccount } from './customer-navigation';

export default function CustomerChrome({ children }: PropsWithChildren) {
  const { session } = useAuth();
  const pathname = usePathname();
  const [keyboard, setKeyboard] = useState(false);
  useEffect(() => {
    const shown = Keyboard.addListener('keyboardDidShow', () => setKeyboard(true));
    const hidden = Keyboard.addListener('keyboardDidHide', () => setKeyboard(false));
    return () => { shown.remove(); hidden.remove(); };
  }, []);
  const account = (session?.user ?? {}) as CustomerAccount;
  const el = session?.user.language === 'el';
  const name = session?.user.name || 'RTEQ';
  const selected = selectedCustomerTab(pathname, account);
  const moreOpen = pathname === '/more';
  return <CustomerChromeContext.Provider value={true}>
    <View style={styles.shell}>
      {!moreOpen && <SafeAreaView edges={['top', 'left', 'right']} style={styles.headerSafe}>
        <View style={styles.header}>
          <Pressable testID="customer-profile" accessibilityRole="button"
            accessibilityLabel={el ? 'Το προφίλ μου' : 'My profile'}
            onPress={() => router.navigate('/profile')} style={styles.profile}>
            <View style={styles.avatar}><Text style={styles.initial}>{name.trim().slice(0, 1).toUpperCase()}</Text></View>
            <View style={styles.identity}><Text style={styles.caption}>{el ? 'Ο λογαριασμός μου' : 'My account'}</Text>
              <Text numberOfLines={1} style={styles.name}>{name}</Text></View>
          </Pressable>
          <Pressable accessibilityRole="button" accessibilityLabel={el ? 'Ειδοποιήσεις' : 'Notifications'}
            onPress={() => router.navigate('/notifications')} style={styles.inbox}>
            <Text accessible={false} style={styles.inboxGlyph}>○</Text>
            <Text style={styles.inboxLabel}>{el ? 'Ενημερώσεις' : 'Updates'}</Text>
          </Pressable>
        </View>
      </SafeAreaView>}
      <View style={styles.body}>{children}</View>
      {!keyboard && !moreOpen && <SafeAreaView edges={['bottom', 'left', 'right']} style={styles.bottomSafe}>
        <View style={styles.tabs} testID="customer-bottom-navigation">
          {customerTabs(account).map(tab => <Pressable key={tab.id} testID={'customer-tab-' + tab.id}
            accessibilityRole="tab" accessibilityLabel={el ? tab.el : tab.en}
            accessibilityState={{ selected: selected === tab.id }}
            onPress={() => router.navigate(tab.href as Href)}
            style={({ pressed }) => [styles.tab, selected === tab.id && styles.selected, pressed && styles.pressed]}>
            <Text accessible={false} style={[styles.glyph, selected === tab.id && styles.selectedText]}>{tab.glyph}</Text>
            <Text numberOfLines={1} style={[styles.label, selected === tab.id && styles.selectedText]}>{el ? tab.el : tab.en}</Text>
          </Pressable>)}
        </View>
      </SafeAreaView>}
    </View>
  </CustomerChromeContext.Provider>;
}

const styles = StyleSheet.create({
  shell: { flex: 1, backgroundColor: colors.ink },
  headerSafe: { backgroundColor: colors.ink, borderBottomWidth: 1, borderBottomColor: colors.line },
  header: { flexDirection: 'row', alignItems: 'center', paddingHorizontal: 16, paddingVertical: 10, gap: 12 },
  profile: { flex: 1, minHeight: 48, flexDirection: 'row', gap: 11, alignItems: 'center' },
  avatar: { width: 42, height: 42, borderRadius: 16, backgroundColor: colors.accent, justifyContent: 'center', alignItems: 'center' },
  initial: { color: colors.accentInk, fontWeight: '800', fontSize: 20 },
  identity: { flex: 1 },
  caption: { color: colors.muted, fontSize: 10, marginBottom: 3 },
  name: { color: colors.paper, fontSize: 14, fontWeight: '700' },
  inbox: { minHeight: 48, minWidth: 58, justifyContent: 'center', alignItems: 'center' },
  inboxGlyph: { color: colors.accent, fontSize: 23, lineHeight: 25 },
  inboxLabel: { color: colors.muted, fontSize: 10 },
  body: { flex: 1, minHeight: 0 },
  bottomSafe: { backgroundColor: colors.panel, borderTopWidth: 1, borderTopColor: colors.line },
  tabs: { flexDirection: 'row', paddingHorizontal: 4, paddingVertical: 6, maxWidth: 740, width: '100%', alignSelf: 'center' },
  tab: { flex: 1, minWidth: 0, minHeight: 58, alignItems: 'center', justifyContent: 'center', gap: 4, borderRadius: 14, paddingHorizontal: 2 },
  selected: { backgroundColor: colors.panelRaised },
  pressed: { opacity: 0.7 },
  glyph: { color: colors.muted, fontSize: 23, lineHeight: 27, fontWeight: '700' },
  label: { color: colors.muted, fontSize: 10, fontWeight: '700' },
  selectedText: { color: colors.accent },
});
