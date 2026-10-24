export type MobileUser = {
  id: string;
  name: string;
  email: string;
  roles: string[];
  language?: 'en' | 'el';
  avatar_url?: string | null;
};

export type MobileSession = {
  access_token: string;
  token_type: 'Bearer';
  expires_at: string;
  expires_in: number;
  user: MobileUser;
  trusted_device_token?: string;
};

export type MfaChallenge = {
  mfa_required: true;
  challenge: string;
  enrollment: boolean;
  remember_device_allowed: boolean;
  recovery_available: boolean;
  provisioning_uri?: string;
  secret?: string;
};

export type MobileLoginResult = MobileSession | MfaChallenge;

export type MobileDeviceSession = {
  id: string;
  created_at: string;
  last_active?: string;
  expires_at: string;
  current: boolean;
};

export type TrustedDevice = {
  id: string;
  created_at: string;
  last_used_at?: string;
  expires_at: string;
  created_from_user_agent?: string;
  current: boolean;
};

export type MobileSupportTicket = {
  id: string;
  ticket_no?: string;
  subject: string;
  category: 'technical' | 'sales';
  priority: 'normal' | 'high' | 'urgent';
  status: 'open' | 'working' | 'waiting' | 'resolved' | 'closed';
  created_at: string;
  updated_at?: string;
  customer_name?: string;
};

export type MobileTicketMessage = {
  id: string;
  body: string;
  internal?: boolean;
  author_id?: string;
  author_name: string;
  created_at: string;
};

export type MobileSupportTicketDetail = MobileSupportTicket & {
  messages: MobileTicketMessage[];
  eligible?: boolean;
  attachments?: { id: string; original_filename: string; status: string; created_at: string }[];
};

export type MobileFileOrderSummary = {
  id: string;
  order_no?: string;
  status: string;
  created_at: string;
  updated_at?: string;
  vehicle?: string;
  ecu?: string;
  items?: MobileFileOrderItem[];
};

export type MobileFileOrderItem = {
  id: string;
  name?: string | Record<string, string>;
  state?: string;
  service_id?: string;
  delivery_asset_id?: string;
  fitment?: { state?: string; message?: string };
  customer_revision_requests?: { id?: string; status?: string; reason?: string; requested_at?: string }[];
};

export type MobileFileAsset = {
  id: string;
  original_filename: string;
  role: string;
  category?: string;
  status: string;
  content_type?: string;
  size?: number;
  created_at?: string;
  version_no?: number;
};

export type MobileFileOrderDetail = MobileFileOrderSummary & {
  token_total?: number;
  notes?: string;
  items: MobileFileOrderItem[];
  assets: MobileFileAsset[];
  status_history?: { id?: string; from_status?: string; to_status: string; occurred_at: string; customer_message?: string }[];
};

export type MobileFileOrderMessage = {
  id: string;
  kind: 'message' | 'information_request' | 'internal_note' | 'reply';
  body: string;
  reply_to_id?: string | null;
  answered?: boolean;
  author_id?: string;
  author_name: string;
  created_at: string;
};

export type MobileNotificationPreferences = { in_app: boolean; email: boolean };

export type MobilePortalNotification = {
  id: string;
  customer_id: string;
  kind: 'file_order_status' | 'file_order_question' | 'license_expiry' | 'shop_shipment_update' | 'support_ticket_reply';
  title?: string;
  created_at: string;
  read: boolean;
  order_id?: string;
  order_no?: string;
  from_status?: string;
  to_status?: string;
  customer_message?: string;
  days_remaining?: number;
  license_id?: string;
  license_domain?: string;
  expires_at?: string;
  shipment_id?: string;
  shipment_no?: string;
  shipment_status?: string;
  carrier?: string;
  tracking_number?: string;
  tracking_url?: string;
  ticket_id?: string;
  ticket_no?: string;
  subject?: string;
};

export class MobileApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code?: string,
  ) {
    super(message);
    this.name = 'MobileApiError';
  }
}

function apiRoot(): string {
  const configured = process.env.EXPO_PUBLIC_API_BASE_URL?.trim();
  if (!configured) {
    throw new MobileApiError(
      'The app is not connected to the RTEQ API. Configure EXPO_PUBLIC_API_BASE_URL.',
      0,
      'API_NOT_CONFIGURED',
    );
  }

  let base: URL;
  try {
    base = new URL(configured);
  } catch {
    throw new MobileApiError('The configured RTEQ API URL is invalid.', 0, 'API_URL_INVALID');
  }

  if (base.protocol !== 'https:' || base.username || base.password || base.search || base.hash) {
    throw new MobileApiError('The RTEQ API URL must use HTTPS and contain no credentials.', 0, 'API_URL_INVALID');
  }

  const path = base.pathname.replace(/\/+$/, '');
  const apiPath = path.endsWith('/api/v1') ? path : `${path}/api/v1`;
  return `${base.origin}${apiPath}`;
}

async function requestJson<T>(
  path: string,
  options: { method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'; body?: unknown; token?: string; idempotencyKey?: string } = {},
): Promise<T> {
  const url = `${apiRoot()}${path}`;
  let response: Response;
  try {
    response = await fetch(url, {
      method: options.method ?? 'GET',
      headers: {
        Accept: 'application/json',
        ...(options.body ? { 'Content-Type': 'application/json' } : {}),
        ...(options.token ? { Authorization: `Bearer ${options.token}` } : {}),
        ...(options.idempotencyKey ? { 'Idempotency-Key': options.idempotencyKey } : {}),
      },
      ...(options.body ? { body: JSON.stringify(options.body) } : {}),
    });
  } catch {
    throw new MobileApiError('Unable to reach RTEQ. Check your connection and try again.', 0, 'NETWORK_ERROR');
  }

  const payload = await response.json().catch(() => ({}));
  if (!response.ok) {
    const detail = payload?.detail ?? payload?.error ?? payload;
    const message = detail?.message ?? detail?.detail ?? 'The request could not be completed.';
    throw new MobileApiError(message, response.status, detail?.code);
  }
  return payload as T;
}

export function signIn(email: string, password: string, trustedDeviceToken?: string | null) {
  return requestJson<MobileLoginResult>('/auth/mobile/login', {
    method: 'POST',
    body: {
      email: email.trim().toLowerCase(),
      password,
      ...(trustedDeviceToken ? { trusted_device_token: trustedDeviceToken } : {}),
    },
  });
}

export function verifyMfa(
  challenge: string,
  code: string,
  rememberDeviceDays: 30 | 60 | 90 | null,
) {
  return requestJson<MobileSession>('/auth/mobile/mfa', {
    method: 'POST',
    body: {
      challenge,
      code: code.trim(),
      ...(rememberDeviceDays ? { remember_device_days: rememberDeviceDays } : {}),
    },
  });
}

export async function currentUser(token: string) {
  const result = await requestJson<{ user: MobileUser }>('/auth/mobile/me', { token });
  return result.user;
}

export function signOut(token: string) {
  return requestJson<{ ok: true }>('/auth/mobile/logout', { method: 'POST', token });
}

export function listSessions(token: string) {
  return requestJson<MobileDeviceSession[]>('/auth/mobile/sessions', { token });
}

export function revokeSession(token: string, sessionId: string) {
  return requestJson<{ ok: true }>(`/auth/mobile/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
    token,
  });
}

export function listTrustedDevices(token: string) {
  return requestJson<TrustedDevice[]>('/auth/profile/trusted-devices', { token });
}

export function revokeTrustedDevice(token: string, deviceId: string) {
  return requestJson<{ ok: true; current_session_preserved: boolean }>(
    `/auth/profile/trusted-devices/${encodeURIComponent(deviceId)}`,
    { method: 'DELETE', token },
  );
}

export function listSupportTickets(token: string) {
  return requestJson<MobileSupportTicket[]>('/support/tickets', { token });
}

export function getSupportTicket(token: string, ticketId: string) {
  return requestJson<MobileSupportTicketDetail>(`/support/tickets/${encodeURIComponent(ticketId)}`, { token });
}

export function replyToSupportTicket(token: string, ticketId: string, body: string, idempotencyKey: string) {
  return requestJson<MobileTicketMessage>(`/support/tickets/${encodeURIComponent(ticketId)}/messages`, {
    method: 'POST',
    body: { body, internal: false },
    token,
    idempotencyKey,
  });
}

export function listMobileFileOrders(token: string, cursor?: string | null) {
  const query = new URLSearchParams({ limit: '50' });
  if (cursor) query.set('cursor', cursor);
  return requestJson<{ items: MobileFileOrderSummary[]; next_cursor: string | null }>(`/file-orders/page?${query}`, { token });
}

export function getMobileFileOrder(token: string, orderId: string) {
  return requestJson<MobileFileOrderDetail>(`/file-orders/${encodeURIComponent(orderId)}`, { token });
}

export function mobileFileAssetDownloadUrl(fileId: string) {
  return `${apiRoot()}/files/${encodeURIComponent(fileId)}/download`;
}

export function listMobileFileOrderMessages(token: string, orderId: string) {
  return requestJson<{ messages: MobileFileOrderMessage[]; action_required: number }>(
    `/file-orders/${encodeURIComponent(orderId)}/messages`, { token },
  );
}

export function sendMobileFileOrderMessage(
  token: string,
  orderId: string,
  body: string,
  idempotencyKey: string,
  replyToId?: string | null,
) {
  return requestJson<MobileFileOrderMessage>(`/file-orders/${encodeURIComponent(orderId)}/messages`, {
    method: 'POST',
    body: { body, kind: replyToId ? 'reply' : 'message', ...(replyToId ? { reply_to_id: replyToId } : {}) },
    token,
    idempotencyKey,
  });
}

export function getMobileNotificationPreferences(token: string) {
  return requestJson<{ notification_preferences: MobileNotificationPreferences; email_delivery_available: boolean }>('/profile', { token });
}

export function updateMobileNotificationPreferences(token: string, preferences: Partial<MobileNotificationPreferences>) {
  return requestJson<{ notification_preferences: MobileNotificationPreferences }>('/profile/notifications', {
    method: 'PATCH', body: preferences, token,
  });
}

export function listMobileNotifications(token: string) {
  return requestJson<MobilePortalNotification[]>('/mobile/notifications', { token });
}

export function markMobileNotificationRead(token: string, notificationId: string) {
  return requestJson<{ ok: true }>(`/mobile/notifications/${encodeURIComponent(notificationId)}/read`, {
    method: 'POST', token,
  });
}

export function newMobileRequestKey() {
  return `mobile-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}
