type SupportAccount = {roles?: string[]; permissions?: string[]};

// Shared visibility rule only. The API still checks the customer relationship
// and device entitlement before accepting a request.
export function isPortalCustomer({roles = []}: SupportAccount) {
  return roles.length > 0 && roles.every(role => role === 'customer' || role === 'dealer');
}

export function canRequestSupport(user: SupportAccount) {
  return isPortalCustomer(user) &&
    Boolean(user.permissions?.some(permission => permission === 'self.write' || permission === 'dealer.read'));
}
