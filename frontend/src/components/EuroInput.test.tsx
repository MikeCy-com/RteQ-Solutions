import {decimalAmount,parseEuro} from './EuroInput';

describe('EuroInput exact minor-unit conversion',()=>{
 test.each([
  ['', ''],
  ['0','0'],
  ['1','100'],
  ['1.2','120'],
  ['1.20','120'],
  ['12,34','1234'],
  ['00012.34','1234'],
  ['99999999999.99','9999999999999'],
 ])('parses %s into integer minor units', (input,expected)=>{
  expect(parseEuro(input)).toBe(expected);
 });
 test.each(['-1','1.234','1,234','abc','1.2.3',' 1.00','1.00 '])('rejects invalid monetary input %s',input=>{
  expect(parseEuro(input)).toBeNull();
 });
 test.each([
  ['0','0.00'],
  ['1','0.01'],
  ['12','0.12'],
  ['1234','12.34'],
  ['123456','1234.56'],
 ])('formats minor units %s without floating point', (input,expected)=>{
  expect(decimalAmount(input)).toBe(expected);
 });
});
