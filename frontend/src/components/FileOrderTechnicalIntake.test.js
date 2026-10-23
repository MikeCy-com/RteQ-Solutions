
import {hasTechnicalIntakeData} from '../file-order-technical-intake';

test('detects customer-reported intake without treating empty defaults as edits', () => {
  expect(hasTechnicalIntakeData({vehicle:{},control_units:[]})).toBe(false);
  expect(hasTechnicalIntakeData({vehicle:{make:'Audi',model_year:2022},control_units:[]})).toBe(true);
  expect(hasTechnicalIntakeData({vehicle:{},control_units:[{unit_type:'ecu',manufacturer:'Bosch'}]})).toBe(true);
});
