import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import Administration from './Administration';
import {api} from '../api';

jest.mock('../api', () => ({api: jest.fn()}));
jest.mock('../context', () => ({useApp: () => ({
  user: {id: 'owner', roles: ['super_admin'], permissions: ['users.write']},
  language: 'en', t: key => key, error: jest.fn(),
})}));
jest.mock('../hooks', () => ({useResourceEffect: (fn, deps) => require('react').useEffect(fn, deps)}));
jest.mock('react-router-dom', () => ({useSearchParams: () => [new URLSearchParams('tab=users'), jest.fn()]}));
jest.mock('sonner', () => ({toast: {success: jest.fn()}}));
jest.mock('../components/Elements', () => ({
  Button: ({children, variant, ...props}) => <button {...props}>{children}</button>,
  Modal: ({children, description, open}) => open ? <div>{description}{children}</div> : null,
  PageHeading: () => null, Badge: () => null, Empty: () => null, Tabs: () => null,
}));
jest.mock('../components/EmailOutbox', () => () => null);
jest.mock('../components/DeliveryProviderSettings', () => () => null);
jest.mock('../components/AiOutboxReview', () => () => null);
jest.mock('../components/FileScanReview', () => () => null);
jest.mock('../components/OperationalHealth', () => () => null);
jest.mock('../components/FileRetentionReview', () => () => null);
jest.mock('../components/LoyaltyProgramSettings', () => () => null);
jest.mock('../components/RoleCapabilityMatrix', () => () => null);
jest.mock('../components/UserPermissionOverrides', () => () => null);
jest.mock('../components/DealerAccessAdmin', () => () => null);
jest.mock('./PosWorkspace', () => () => null);
jest.mock('../components/IntegrationOverview', () => ({}));

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

test('a Super Admin can inspect and cancel a role change before applying it once', async () => {
  const staff = {id: 'staff', name: 'Test person', email: 'person@example.test', roles: ['marketing'], status: 'active'};
  api.mockImplementation(async path => path === '/admin/users' ? [staff] : []);
  const container = document.createElement('div');
  document.body.appendChild(container);
  const root = createRoot(container);
  const get = id => container.querySelector('[data-testid="' + id + '"]');
  const click = id => act(async () => { get(id).click(); });
  const updates = () => api.mock.calls.filter(call => call[1] === 'PATCH');
  try {
    await act(async () => { root.render(<Administration/>); });
    await click('module-role-technician-staff');
    expect(container.textContent).toContain('Add technician');
    expect(updates()).toHaveLength(0);
    await click('edit-cancel');
    expect(get('module-role-technician-staff').checked).toBe(false);
    await click('module-role-technician-staff');
    await click('edit-confirm');
    expect(updates()).toEqual([['/admin/users/staff/roles', 'PATCH', {roles: ['marketing', 'technician']}]]);
    expect(get('module-role-technician-staff').checked).toBe(true);
    await click('module-role-marketing-staff');
    expect(container.textContent).toContain('Remove marketing');
    await click('edit-cancel');
    expect(updates()).toHaveLength(1);
  } finally {
    await act(async () => root.unmount());
    container.remove();
  }
});
