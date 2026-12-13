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
      if (data?.screen === 'notifications') {
        const noticeId = typeof data.notice_id === 'string' ? data.notice_id : '';
        const orderId = typeof data.order_id === 'string' ? data.order_id : '';
        const ticketId = typeof data.ticket_id === 'string' ? data.ticket_id : '';
        // Open the related mobile workspace directly when the push contains a
        // supported entity reference; otherwise show the selected notification.
        if (data.kind === 'file_order_status' || data.kind === 'file_order_question') {
          if (orderId) router.push({ pathname: '/files/[orderId]', params: { orderId } });
          else router.push(noticeId ? { pathname: '/notifications', params: { noticeId } } : '/notifications');
        } else if (data.kind === 'support_ticket_reply') {
          if (ticketId) router.push({ pathname: '/support/[ticketId]', params: { ticketId } });
          else router.push(noticeId ? { pathname: '/notifications', params: { noticeId } } : '/notifications');
        } else if (data.kind === 'license_expiry') {
          router.push('/vehicles');
        } else {
          router.push(noticeId ? { pathname: '/notifications', params: { noticeId } } : '/notifications');
        }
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
