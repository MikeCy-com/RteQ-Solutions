import React, {act} from 'react';
import {createRoot} from 'react-dom/client';
import FileOrderFitment from './FileOrderFitment';

globalThis.IS_REACT_ACT_ENVIRONMENT = true;

test('shows saved customer technical intake details on the order', async () => {
  const container = document.createElement('div');
  const root = createRoot(container);

  await act(async () => {
    root.render(React.createElement(FileOrderFitment, {
      items: [],
      language: 'en',
      vehicleSnapshot: {
        make: 'BMW',
        model: '330d',
        year: 2020,
        registration_country: 'CY',
        modifications: 'Upgraded intercooler',
        technical_details: 'ECU read using bench method',
        internal_notes: 'Staff-only note',
      },
    }));
  });

  expect(container.querySelector('[data-testid="file-order-customer-details"]')).not.toBeNull();
  expect(container.textContent).toContain('Registration country');
  expect(container.textContent).toContain('CY');
  expect(container.textContent).toContain('Upgraded intercooler');
  expect(container.textContent).toContain('ECU read using bench method');
  expect(container.textContent).not.toContain('Staff-only note');

  await act(async () => root.unmount());
});
