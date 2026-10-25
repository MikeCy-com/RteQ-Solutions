import * as SecureStore from 'expo-secure-store';
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type PropsWithChildren,
} from 'react';

import {
  currentUser,
  MobileApiError,
  removeMobilePushDevice,
  signIn as requestSignIn,
  signOut as requestSignOut,
  verifyMfa as requestMfa,
  type MfaChallenge,
  type MobileSession,
  type MobileUser,
} from './api';

const SESSION_KEY = 'rteq.portal.mobile.session.v1';
const TRUSTED_DEVICE_KEY = 'rteq.portal.mobile.trusted-device.v1';
const PUSH_INSTALLATION_KEY = 'rteq.portal.mobile.push-installation.v1';

type StoredSession = Pick<MobileSession, 'access_token' | 'expires_at' | 'user'>;

type AuthContextValue = {
  session: StoredSession | null;
  trustedDeviceToken: string | null;
  isLoading: boolean;
  signIn: (email: string, password: string) => Promise<MfaChallenge | null>;
  completeMfa: (
    challenge: string,
    code: string,
    rememberDeviceDays: 30 | 60 | 90 | null,
  ) => Promise<void>;
  signOut: () => Promise<void>;
  refreshProfile: () => Promise<void>;
  clearTrustedDevice: () => Promise<void>;
  replaceSession: (session: MobileSession) => Promise<void>;
};

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: PropsWithChildren) {
  const [session, setSession] = useState<StoredSession | null>(null);
  const [trustedDeviceToken, setTrustedDeviceToken] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState(true);

  const saveSession = useCallback(async (value: StoredSession | null) => {
    if (value) {
      await SecureStore.setItemAsync(SESSION_KEY, JSON.stringify(value));
    } else {
      await SecureStore.deleteItemAsync(SESSION_KEY);
    }
    setSession(value);
  }, []);

  const storeMobileSession = useCallback(async (value: MobileSession) => {
    const next: StoredSession = {
      access_token: value.access_token,
      expires_at: value.expires_at,
      user: value.user,
    };
    await saveSession(next);
    if (value.trusted_device_token) {
      await SecureStore.setItemAsync(TRUSTED_DEVICE_KEY, value.trusted_device_token);
      setTrustedDeviceToken(value.trusted_device_token);
    }
  }, [saveSession]);

  const refreshProfile = useCallback(async () => {
    if (!session) return;
    try {
      const user = await currentUser(session.access_token);
      await saveSession({ ...session, user });
    } catch (error) {
      if (error instanceof MobileApiError && error.status === 401) {
        await saveSession(null);
      }
      throw error;
    }
  }, [saveSession, session]);

  useEffect(() => {
    let active = true;
    async function restore() {
      try {
        const [storedSession, storedTrustedDevice] = await Promise.all([
          SecureStore.getItemAsync(SESSION_KEY),
          SecureStore.getItemAsync(TRUSTED_DEVICE_KEY),
        ]);
        if (!active) return;
        setTrustedDeviceToken(storedTrustedDevice);
        if (!storedSession) return;

        const parsed = JSON.parse(storedSession) as StoredSession;
        if (!parsed.access_token || Date.parse(parsed.expires_at) <= Date.now()) {
          await SecureStore.deleteItemAsync(SESSION_KEY);
          return;
        }
        setSession(parsed);
        try {
          const user = await currentUser(parsed.access_token);
          if (active) {
            const refreshed = { ...parsed, user };
            setSession(refreshed);
            await SecureStore.setItemAsync(SESSION_KEY, JSON.stringify(refreshed));
          }
        } catch (error) {
          if (error instanceof MobileApiError && error.status === 401) {
            await SecureStore.deleteItemAsync(SESSION_KEY);
            if (active) setSession(null);
          }
          // A transient network failure keeps the unexpired session available for retry.
        }
      } catch {
        await SecureStore.deleteItemAsync(SESSION_KEY).catch(() => undefined);
        if (active) setSession(null);
      } finally {
        if (active) setIsLoading(false);
      }
    }
    void restore();
    return () => {
      active = false;
    };
  }, []);

  const signIn = useCallback(async (email: string, password: string) => {
    const response = await requestSignIn(email, password, trustedDeviceToken);
    if ('mfa_required' in response) {
      await SecureStore.deleteItemAsync(TRUSTED_DEVICE_KEY);
      setTrustedDeviceToken(null);
      return response;
    }
    await storeMobileSession(response);
    return null;
  }, [storeMobileSession, trustedDeviceToken]);

  const completeMfa = useCallback(async (
    challenge: string,
    code: string,
    rememberDeviceDays: 30 | 60 | 90 | null,
  ) => {
    const response = await requestMfa(challenge, code, rememberDeviceDays);
    await storeMobileSession(response);
  }, [storeMobileSession]);

  const signOut = useCallback(async () => {
    if (session) {
      try {
        const installationId = await SecureStore.getItemAsync(PUSH_INSTALLATION_KEY);
        if (installationId) await removeMobilePushDevice(session.access_token, installationId);
      } catch {
        // Device revocation is best effort; the push payload contains no account details.
      }
      try {
        await requestSignOut(session.access_token);
      } catch {
        // Clear local credentials even if the connection is unavailable.
      }
    }
    await saveSession(null);
  }, [saveSession, session]);

  const clearTrustedDevice = useCallback(async () => {
    await SecureStore.deleteItemAsync(TRUSTED_DEVICE_KEY);
    setTrustedDeviceToken(null);
  }, []);

  const value = useMemo<AuthContextValue>(() => ({
    session,
    trustedDeviceToken,
    isLoading,
    signIn,
    completeMfa,
    signOut,
    refreshProfile,
    clearTrustedDevice,
    replaceSession: storeMobileSession,
  }), [
    clearTrustedDevice,
    completeMfa,
    isLoading,
    refreshProfile,
    session,
    signIn,
    signOut,
    storeMobileSession,
    trustedDeviceToken,
  ]);

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) throw new Error('useAuth must be used inside AuthProvider.');
  return context;
}

export type { MobileUser };
