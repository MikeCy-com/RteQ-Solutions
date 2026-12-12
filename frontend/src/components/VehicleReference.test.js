import {referenceFor} from './VehicleReference';
import references from '../manufacturer-references.json';
const {logos,models}=references;
test('reference rows require the exact make and model and attach a source to engine examples',()=>{
 expect(referenceFor('Toyota','Corolla').codes).toContain('2ZR-FXE');
 expect(referenceFor('Volvo','FH16').codes).toEqual(['D17']);
 expect(referenceFor('Volvo','FH').codes).not.toContain('D17');
 expect(referenceFor('Other','FH16')).toBeUndefined();
 expect(referenceFor('Toyota','New Yaris')).toBeUndefined();
 expect(new Set(models.map(r=>r.make+'/'+r.model)).size).toBe(models.length);
 for(const row of models){
  expect(row.source).toMatch(/^https:/);
  if(row.codes.length)expect(row.spec).toMatch(/^https:/);
  if(row.photo)expect(row.photo).toMatch(/^https:/);
 }
 for(const logo of logos)expect(logo.image).toMatch(/^https:/);
});