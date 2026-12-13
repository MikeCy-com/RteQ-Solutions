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

export type MobileSupportAccount = {
  id: string;
  business_name?: string;
  name?: string;
  status: string;
};

export type MobileSupportTicketOptions = {
  vehicles: { id: string; make: string; model: string; year?: number | null; engine?: string | null }[];
  tools: { id: string; name?: string; brand?: string; sku?: string; product_id?: string }[];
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

export type MobileNotificationPreferences = { in_app: boolean; email: boolean; push: boolean };

export type MobilePortalNotification = {
  id: string;
  customer_id: string;
  kind: 'file_order_status' | 'file_order_question' | 'license_expiry' | 'shop_shipment_update' | 'support_ticket_reply' | 'abandoned_cart';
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
  cart_item_count?: number;
  cart_url?: string;
  ticket_id?: string;
  ticket_no?: string;
  subject?: string;
};


export type MobileShopOrder = {
  id: string;
  order_no?: string;
  payment_status?: string;
  fulfilment_status?: string;
  created_at: string;
  currency?: string;
  amount_total_minor?: number;
  items?: { product_id?: string; title?: string; sku?: string; quantity?: number; total_minor?: number }[];
};

export type MobileShopShipment = {
  id: string;
  shipment_no?: string;
  status: string;
  carrier?: string;
  tracking_number?: string;
  tracking_url?: string;
  customer_message?: string;
};

export type MobileSavedCart = {
  items: { product_id: string; variant_id?: string; quantity: number; title?: Record<string, string>; sku?: string; variant_name?: Record<string, string> }[];
  idle: boolean;
};

export type MobileWalletAccount = {
  id: string;
  business_name?: string;
  name?: string;
  status: string;
  wallet_enabled?: boolean;
};

export type MobileVehicleAccount = {
  id: string;
  business_name?: string;
  name?: string;
  status: string;
  can_write: boolean;
};

export type MobileVehicleControlUnit = {
  unit_type: 'ecu' | 'tcu' | 'other';
  manufacturer?: string;
  model?: string;
  hardware_ids?: string[];
  software_ids?: string[];
  calibration_ids?: string[];
};

export type MobileVehicle = {
  id: string;
  record_version?: number;
  make: string;
  model: string;
  year?: number | null;
  engine?: string;
  transmission?: string;
  fuel_type?: string;
  ecu_identifier?: string;
  tcu_identifier?: string;
  technical_control_units?: MobileVehicleControlUnit[];
  vin?: string;
  vin_available?: boolean;
  license_plate?: string;
  license_plate_available?: boolean;
  registration_country?: string;
  mileage_km?: number | null;
  modifications?: string;
  technical_details?: string;
};

export type MobileVehicleInput = Omit<MobileVehicle,
  'id' | 'vin_available' | 'license_plate_available'>;

export type MobileFinanceWallet = {
  available: number | null;
  reserved: number;
  current_balance: number | null;
  credited: number;
  spent: number;
  refunded: number;
  reconciliation_required: boolean;
  conversion_rate: number;
  currency: string;
  posting_enabled: false;
};

export type MobileWalletLedgerEntry = {
  id: string;
  type: string;
  amount_tokens: number;
  reference_id?: string | null;
  created_at: string;
};

export type MobileInvoiceLine = {
  description: string;
  quantity: number;
  unit_price_minor: number;
  discount_minor?: number;
  subtotal_minor?: number;
  tax_minor?: number | null;
  total_minor?: number | null;
};

export type MobileCustomerInvoice = {
  id: string;
  invoice_no?: string | null;
  status: 'issued' | 'paid' | 'partially_paid' | 'overdue';
  currency: string;
  issued_at?: string | null;
  due_date?: string | null;
  subtotal_minor?: number | null;
  amount_total_minor?: number | null;
  total_minor?: number | null;
  lines?: MobileInvoiceLine[];
};

export type MobileCreditNote = {
  id: string;
  credit_note_no?: string | null;
  invoice_id: string;
  invoice_no?: string | null;
  status: 'issued';
  currency: string;
  amount_minor?: number | null;
  amount_total_minor?: number | null;
  issued_at?: string | null;
};

export type MobileFinanceTotals = {
  invoiced_minor: number;
  paid_minor: number;
  outstanding_minor: number;
  overdue_minor: number;
  credit_notes_minor: number;
};

export type MobileWalletFinance = {
  wallet: MobileFinanceWallet;
  wallet_entries: MobileWalletLedgerEntry[];
  invoices: MobileCustomerInvoice[];
  credit_notes: MobileCreditNote[];
  totals_by_currency: Record<string, MobileFinanceTotals>;
  posting_enabled: false;
};

export type MobileAiCustomer = { id: string; name?: string; business_name?: string };

export type MobileAiStatus = {
  enabled: boolean;
  mode: 'provider' | 'knowledge_only' | 'disabled';
  generation_enabled: boolean;
  knowledge_only_enabled: boolean;
};

export type MobileAiSource = {
  id: string;
  kind: string;
  title: string;
  text: string;
  path?: string;
  language?: 'en' | 'el';
};

export type MobileAiMessage = {
  id: string;
  role: 'user' | 'assistant';
  body: string;
  status: 'complete' | 'stale' | 'running' | 'failed';
  run_id?: string;
  language?: 'en' | 'el';
  answer?: { answer: string; steps: string[]; missing_information: string[]; needs_human?: boolean };
  sources?: MobileAiSource[];
  can_escalate?: boolean;
  ticket_id?: string;
  ticket_no?: string;
  correction_article_id?: string;
};

export type MobileAiConversationSummary = {
  id: string;
  customer_id?: string | null;
  title?: string;
  language: 'en' | 'el';
  updated_at?: string;
};

export type MobileAiConversation = MobileAiConversationSummary & {
  tool_id?: string | null;
  messages: MobileAiMessage[];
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
  options: { method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'; body?: unknown; token?: string; idempotencyKey?: string } = {},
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

async function requestEventResult<T>(path: string, body: unknown, token: string): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${apiRoot()}${path}`, {
      method: 'POST',
      headers: {
        Accept: 'text/event-stream',
        'Content-Type': 'application/json',
        Authorization: `Bearer ${token}`,
      },
      body: JSON.stringify(body),
    });
  } catch {
    throw new MobileApiError('Unable to reach RTEQ. Check your connection and try again.', 0, 'NETWORK_ERROR');
  }

  const payload = await response.text();
  if (!response.ok) {
    let detail: any = {};
    try { detail = JSON.parse(payload)?.detail ?? {}; } catch { /* Use the safe fallback below. */ }
    throw new MobileApiError(
      detail?.message ?? 'The request could not be completed.',
      response.status,
      detail?.code,
    );
  }

  for (const block of payload.split(/\r?\n\r?\n/)) {
    let event = '';
    const data: string[] = [];
    for (const line of block.split(/\r?\n/)) {
      if (line.startsWith('event:')) event = line.slice(6).trim();
      else if (line.startsWith('data:')) data.push(line.slice(5).trimStart());
    }
    if (!data.length) continue;
    let value: any;
    try { value = JSON.parse(data.join('\n')); } catch { continue; }
    if (event === 'error') {
      throw new MobileApiError(value.message ?? 'RTEQ AI could not produce a verified answer.', 502, value.code);
    }
    if (event === 'done') return value as T;
  }
  throw new MobileApiError('RTEQ AI did not return a completed answer. Try again.', 502, 'AI_STREAM_INCOMPLETE');
}

export function getMobileAiStatus(token: string) {
  return requestJson<MobileAiStatus>('/ai/status', { token });
}

export function listMobileAiCustomers(token: string) {
  return requestJson<MobileAiCustomer[]>('/ai/customers', { token });
}

export function listMobileAiConversations(token: string) {
  return requestJson<MobileAiConversationSummary[]>('/ai/conversations', { token });
}

export function getMobileAiConversation(token: string, conversationId: string) {
  return requestJson<MobileAiConversation>(`/ai/conversations/${encodeURIComponent(conversationId)}`, { token });
}

export function createMobileAiConversation(token: string, customerId: string | null, language: 'en' | 'el') {
  return requestJson<MobileAiConversationSummary>('/ai/conversations', {
    method: 'POST', body: { customer_id: customerId, tool_id: null, language }, token,
  });
}

export function askMobileAiConversation(
  token: string,
  conversationId: string,
  question: string,
  language: 'en' | 'el',
) {
  return requestEventResult<{ message: MobileAiMessage; can_escalate: boolean; escalation_reason?: string }>(
    `/ai/conversations/${encodeURIComponent(conversationId)}/ask`,
    { question: question.trim(), request_id: newMobileRequestKey(), language },
    token,
  );
}

export function proposeMobileAiCorrection(
  token: string,
  conversationId: string,
  messageId: string,
  correction: { title: string; category: string; content: string; language: 'en' | 'el'; reason: string; customer_id?: string | null },
) {
  return requestJson<{ id: string; title: string; status: string; customer_id?: string | null }>(
    `/ai/conversations/${encodeURIComponent(conversationId)}/messages/${encodeURIComponent(messageId)}/correction`,
    { method: 'POST', body: { ...correction, visibility: correction.customer_id ? 'customer_specific' : 'customer' }, token },
  );
}

export function escalateMobileAiAnswer(
  token: string,
  runId: string,
  details: { subject: string; description: string },
) {
  return requestJson<{ ticket_id: string; ticket_no: string; assignment: string }>(
    `/ai/runs/${encodeURIComponent(runId)}/escalate`,
    { method: 'POST', body: { confirmed: true, ...details }, token },
  );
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

export function listMobileSupportAccounts(token: string) {
  return requestJson<MobileSupportAccount[]>('/mobile/support-accounts', { token });
}

export function getMobileSupportTicketOptions(token: string, customerId: string) {
  const query = new URLSearchParams({ customer_id: customerId });
  return requestJson<MobileSupportTicketOptions>(`/support/ticket-options?${query}`, { token });
}

export function createMobileSupportTicket(
  token: string,
  body: {
    customer_id: string;
    subject: string;
    description: string;
    category: 'technical' | 'sales';
    priority: 'normal' | 'high' | 'urgent';
    tool_id?: string | null;
    vehicle_id?: string | null;
  },
  idempotencyKey: string,
) {
  return requestJson<MobileSupportTicket>('/support/tickets', {
    method: 'POST',
    body,
    token,
    idempotencyKey,
  });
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
  return requestJson<{ notification_preferences: MobileNotificationPreferences; email_delivery_available: boolean; push_delivery_available: boolean }>('/profile', { token });
}

export function updateMobileNotificationPreferences(token: string, preferences: Partial<MobileNotificationPreferences>) {
  return requestJson<{ notification_preferences: MobileNotificationPreferences }>('/profile/notifications', {
    method: 'PATCH', body: preferences, token,
  });
}


export function listMobileShopOrders(token: string) {
  return requestJson<MobileShopOrder[]>('/shop/customer/orders', { token });
}

export function listMobileShopShipments(token: string, orderId: string) {
  return requestJson<MobileShopShipment[]>(`/shop/customer/orders/${encodeURIComponent(orderId)}/shipments`, { token });
}

export function getMobileSavedCart(token: string) {
  return requestJson<MobileSavedCart>('/shop/saved-cart', { token });
}

export function listMobileNotifications(token: string) {
  return requestJson<MobilePortalNotification[]>('/mobile/notifications', { token });
}

export function markMobileNotificationRead(token: string, notificationId: string) {
  return requestJson<{ ok: true }>(`/mobile/notifications/${encodeURIComponent(notificationId)}/read`, {
    method: 'POST', token,
  });
}

export function registerMobilePushDevice(
  token: string,
  body: { token: string; installation_id: string; platform: 'android' | 'ios' },
) {
  return requestJson<{ ok: true }>('/mobile/push/device', { method: 'POST', body, token });
}

export function removeMobilePushDevice(token: string, installationId: string) {
  return requestJson<{ ok: true }>('/mobile/push/device', {
    method: 'DELETE', body: { installation_id: installationId }, token,
  });
}

export function listMobileWalletAccounts(token: string) {
  return requestJson<MobileWalletAccount[]>('/mobile/wallet-accounts', { token });
}

export function listMobileVehicleAccounts(token: string) {
  return requestJson<MobileVehicleAccount[]>('/mobile/vehicle-accounts', { token });
}

export function listMobileVehicles(token: string, customerId: string) {
  return requestJson<MobileVehicle[]>(`/customers/${encodeURIComponent(customerId)}/360/records/vehicles`, { token });
}

export function createMobileVehicle(token: string, customerId: string, vehicle: MobileVehicleInput) {
  return requestJson<MobileVehicle>(`/customers/${encodeURIComponent(customerId)}/360/records/vehicles`, {
    method: 'POST', body: vehicle, token,
  });
}

export function updateMobileVehicle(token: string, customerId: string, vehicleId: string, vehicle: MobileVehicleInput) {
  return requestJson<MobileVehicle>(
    `/customers/${encodeURIComponent(customerId)}/360/records/vehicles/${encodeURIComponent(vehicleId)}`,
    { method: 'PUT', body: vehicle, token },
  );
}

export function getMobileWalletFinance(token: string, customerId: string) {
  return requestJson<MobileWalletFinance>(`/customers/${encodeURIComponent(customerId)}/360/finance`, { token });
}

export function newMobileRequestKey() {
  return `mobile-${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}-${Math.random().toString(36).slice(2)}`;
}



// Staff POS uses its own short-lived bearer credential, never the customer session.
export type PosStaffSession = {
  access_token: string;
  expires_at: string;
  expires_in: number;
  user: { id: string; name: string; language?: 'en' | 'el' };
};
export type PosPendingSale = {
  id: string;
  cart_id: string;
  provider: 'stripe';
  status: string;
  payment_status: string;
  provider_phase: string;
  provider_intent_id?: string | null;
  amount_total_minor: number;
  currency: string;
  receipt_id?: string | null;
};
export function posStaffLogin(email: string, password: string) {
  return requestJson<{mfa_required: true; challenge: string}>('/pos/mobile/login', {
    method: 'POST', body: {email: email.trim().toLowerCase(), password},
  });
}
export function posStaffMfa(challenge: string, code: string) {
  return requestJson<PosStaffSession>('/pos/mobile/mfa', {
    method: 'POST', body: {challenge, code},
  });
}
export function posStaffSales(token: string) {
  return requestJson<PosPendingSale[]>('/pos/mobile/sales', {token});
}
export function posStaffVerifySale(token: string, saleId: string) {
  return requestJson<PosPendingSale>(`/pos/mobile/sales/${encodeURIComponent(saleId)}/verify`, {method: 'POST', token});
}
export function posStaffLogout(token: string) {
  return requestJson<{ok: true}>('/pos/mobile/logout', {method: 'POST', token});
}


export type PosStripeCollection = {
  sale_id: string;
  location_id: string;
  amount_total_minor: number;
  currency: 'EUR';
  payment_intent_client_secret: string;
  connection_token: string;
};
export function posStaffCollection(token:string,saleId:string) {
  return requestJson<PosStripeCollection>(`/pos/mobile/sales/${encodeURIComponent(saleId)}/collection`, {method:'POST',token});
}
export function posStaffConnectionToken(token:string,saleId:string) {
  return requestJson<{secret:string}>(`/pos/mobile/sales/${encodeURIComponent(saleId)}/connection-token`, {method:'POST',token});
}
