import { useEffect } from 'react';
import { Stack, router } from 'expo-router';
import * as Notifications from 'expo-notifications';
import { StatusBar } from 'expo-status-bar';

import { AuthProvider } from '../auth/AuthProvider';
import { colors } from '../ui/brand';

Notifications.setNotificationHandler({
  handleNotification: async () => ({
    shouldPlaySound: false,
    shouldSetBadge: false,
    shouldShowBanner: true,
    shouldShowList: true,
  }),
});

export default function RootLayout() {
  useEffect(() => {
    const openNotifications = (response: Notifications.NotificationResponse) => {
      const data = response.notification.request.content.data;
      if (data?.target_screen === 'file_order' && typeof data.target_id === 'string') {
        router.push({ pathname: '/files/[orderId]', params: { orderId: data.target_id } });
      } else if (data?.target_screen === 'support_ticket' && typeof data.target_id === 'string') {
        router.push({ pathname: '/support/[ticketId]', params: { ticketId: data.target_id } });
      } else if (data?.target_screen === 'shop_order' && typeof data.target_id === 'string') {
        router.push({ pathname: '/shop', params: { orderId: data.target_id } });
      } else if (data?.target_screen === 'shop_cart') {
        router.push({ pathname: '/shop', params: { cart: '1' } });
      } else if (data?.screen === 'notifications') {
        const params = typeof data.notice_id === 'string' ? { noticeId: data.notice_id } : undefined;
        router.push(params ? { pathname: '/notifications', params } : '/notifications');
      }
      void Notifications.clearLastNotificationResponseAsync();
    };
    const listener = Notifications.addNotificationResponseReceivedListener(openNotifications);
    void Notifications.getLastNotificationResponseAsync().then(response => {
      if (response) openNotifications(response);
    }).catch(() => undefined);
    return () => listener.remove();
  }, []);

  return (
    <AuthProvider>
      <StatusBar style="light" />
      <Stack
        screenOptions={{
          animation: 'fade_from_bottom',
          contentStyle: { backgroundColor: colors.ink },
          headerShown: false,
        }}
      >
        <Stack.Screen name="index" />
        <Stack.Screen name="(auth)" />
        <Stack.Screen name="(app)" />
      </Stack>
    </AuthProvider>
  );
}
