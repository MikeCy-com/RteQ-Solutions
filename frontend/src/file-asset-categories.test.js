import {categoryForFileAsset,defaultFileAssetCategory,fileCategoriesForRole,isReturnFileAsset} from './file-asset-categories';

describe('file-service asset categories',()=>{
 test('role defaults preserve the original upload and return-file workflow',()=>{
  expect(defaultFileAssetCategory('input')).toBe('original');
  expect(defaultFileAssetCategory('output')).toBe('return_file');
  expect(categoryForFileAsset({role:'input'})).toBe('original');
  expect(categoryForFileAsset({role:'output'})).toBe('return_file');
 });

 test('input and output roles offer only the appropriate file categories',()=>{
  expect(fileCategoriesForRole('input')).toEqual(['original','supporting_attachment','diagnostic_report']);
  expect(fileCategoriesForRole('output')).toEqual(['working_version','return_file']);
 });

 test('only a return file is selectable for customer delivery',()=>{
  expect(isReturnFileAsset({role:'output',category:'return_file'})).toBe(true);
  expect(isReturnFileAsset({role:'output',category:'working_version'})).toBe(false);
  expect(isReturnFileAsset({role:'output'})).toBe(true);
  expect(isReturnFileAsset({role:'input',category:'original'})).toBe(false);
 });
});

