# Customer/dealer mobile push

The Expo customer/dealer app supports opt-in account push notifications through Expo Push Service. The API stores Expo tokens encrypted with the existing Fernet key and stores a SHA-256 hash for lookup. Device registration requires an authenticated customer/dealer mobile session, the user's push and in-app preferences, and server push configuration. Staff and browser sessions are rejected.

Notification events create idempotent delivery jobs only for portal users who can currently access the related customer. Push content is generic on the lock screen; the data payload contains only the notification screen name and notice ID. The app fetches the scoped notice after the user opens the app. Disabling push, disabling in-app notifications, or signing out deactivates the device registration.

The worker retries transient Expo send errors with bounded exponential backoff. It checks Expo receipts after the recommended 15-minute wait. `DeviceNotRegistered` receipts disable the device token. A successful Expo receipt means the notification was handed to FCM/APNs; it does not prove that the phone displayed it.

## Deployment setup

1. Create or select the EAS project for `com.rteqsolutions.portal` and set `EXPO_PUBLIC_EAS_PROJECT_ID` in the mobile build environment. Configure FCM v1 credentials for Android. Configure APNs credentials only if iOS is distributed.
2. Build and install an EAS development or production app. Expo Go cannot receive remote Android push notifications.
3. Set `EXPO_PUSH_ENABLED=true` and `EXPO_PUSH_ACCESS_TOKEN` in the API deployment. Keep the access token in server secret storage; never add it to the mobile app or repository.
4. Sign in as a customer/dealer, keep in-app notifications enabled, and opt in to push on the Notifications screen. Verify a support reply or file-order update on a physical device, then verify the Expo receipt state and revocation after sign-out.

Until these credentials are configured, `/auth/profile` reports push delivery unavailable, registration is rejected, and no push jobs are created. In-app and configured SMTP notices continue to follow their existing preferences.
