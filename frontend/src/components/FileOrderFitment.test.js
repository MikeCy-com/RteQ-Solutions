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

test('shows structured order-reported vehicle and ECU identifiers separately from catalogue fitment', async () => {
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(React.createElement(FileOrderFitment, {
      items: [],
      language: 'en',
      customerReport: {
        vehicle: {vehicle_type: 'car', make: 'Audi', model: 'A4', generation: 'B9', engine_code: 'EA897', market: 'EU'},
        control_units: [{unit_type: 'ecu', manufacturer: 'Bosch', model: 'MD1', hardware_ids: ['HW-1'], software_ids: ['SW-1'], calibration_ids: ['CAL-1']}],
      },
    }));
  });
  expect(container.querySelector('[data-testid="file-order-reported-vehicle"]')).not.toBeNull();
  expect(container.querySelector('[data-testid="file-order-reported-unit-0"]')).not.toBeNull();
  expect(container.textContent).toContain('Additional customer-reported details');
  expect(container.textContent).toContain('EA897');
  expect(container.textContent).toContain('HW-1');
  expect(container.textContent).not.toContain('Verification: confirmed');
  await act(async () => root.unmount());
});

test('shows only evidence-backed ECU read/write methods from catalogue units', async () => {
  const container = document.createElement('div');
  const root = createRoot(container);
  await act(async () => {
    root.render(React.createElement(FileOrderFitment, {
      items: [],
      language: 'en',
      controlUnits: [
        {id: 'confirmed', unit_type: 'ecu', manufacturer: 'Bosch', model: 'MD1', verification_state: 'confirmed', read_methods: ['OBD'], write_methods: ['Bench'], source_reference: 'Service manual', verified_on: '2026-01-01'},
        {id: 'review', unit_type: 'tcu', manufacturer: 'ZF', model: '8HP', verification_state: 'needs_review', read_methods: ['Unverified read'], write_methods: ['Unverified write']},
      ],
    }));
  });
  expect(container.textContent).toContain('Read: OBD');
  expect(container.textContent).toContain('Write: Bench');
  expect(container.textContent).toContain('Service manual');
  expect(container.textContent).not.toContain('Unverified read');
  expect(container.textContent).not.toContain('Unverified write');
  await act(async () => root.unmount());
});
