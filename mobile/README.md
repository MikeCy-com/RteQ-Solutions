# RTEQ Portal for Android

The mobile app provides customer/dealer account access against the RTEQ API. It supports password sign-in, TOTP and recovery-code MFA, optional 30/60/90-day trusted-device opt-in, a safe account summary, and session/trusted-device revocation. Signed-in users can review support conversations, File Services orders and messages, portal notifications/preferences, scoped AI question-and-answer conversations, wallet history, and issued invoices with their payment status. Push notifications are separately opt-in, use generic lock-screen text, and require EAS project and backend Expo Push configuration.

The AI assistant answers from approved knowledge and authorized account evidence. Customer corrections become unpublished drafts for staff review. Support escalation is shown only when current account eligibility allows it, and the customer reviews and confirms the request before creation. Finance screens read only the scoped customer projection; they cannot add tokens, issue statutory documents, download invoices, or record online payment.

The app stores the short-lived bearer token and an opted-in trusted-device token with Expo SecureStore. Passwords and MFA challenges remain in memory. It does not store refresh tokens. The backend expires bearer sessions after 30 minutes and rejects them after 15 minutes of inactivity.

## Configure the API

Copy `.env.example` to `.env` and set `EXPO_PUBLIC_API_BASE_URL` to the HTTPS API origin (or an HTTPS path ending in `/api/v1`). Do not add credentials to this value. Do not commit `.env`.

```powershell
Copy-Item .env.example .env
```

To enable push, set `EXPO_PUBLIC_EAS_PROJECT_ID` to the EAS project ID used to build the app. Configure Android FCM v1 credentials in EAS for Android builds; add APNs credentials only if distributing on iOS. On the API deployment, set `EXPO_PUSH_ENABLED=true` and store `EXPO_PUSH_ACCESS_TOKEN` as a server secret. Push stays unavailable unless both app and server configuration are present. Remote push requires an installed development or production build; Expo Go cannot receive Android remote push notifications.

## Run and validate

Use Node.js 22.13 or later for the Expo SDK 58 / React Native 0.88 toolchain.

```powershell
npm ci
npm test
npm run typecheck
npm run lint
npm run export:android
npx expo start --android
```

For an installable development build, follow Expo's development-build or EAS Build workflow. A production signing key, Play Console listing, and the production API origin must be configured before distributing a signed release. No signing key or backend credential belongs in this repository.

