import {MAX_PRIVATE_FILE_BYTES, SUPPORT_EXTENSIONS,CUSTOMER_DOCUMENT_EXTENSIONS,
 TUNING_FILE_EXTENSIONS,privateFileIssue,uploadPrivateBatch} from './private-file-upload';

const file=(name,size=1200)=>({name,size});

test('private uploads reject empty oversized and unsupported extensions',()=>{
 expect(privateFileIssue(file('report.pdf',0),SUPPORT_EXTENSIONS)).toBe('size');
 expect(privateFileIssue(file('report.pdf',MAX_PRIVATE_FILE_BYTES+1),SUPPORT_EXTENSIONS)).toBe('size');
 expect(privateFileIssue(file('payload.exe'),SUPPORT_EXTENSIONS)).toBe('type');
 expect(privateFileIssue(file('suspicious.png.exe'),SUPPORT_EXTENSIONS)).toBe('type');
 expect(privateFileIssue(file('diagnostic.WEBP'),SUPPORT_EXTENSIONS)).toBeNull();
 expect(privateFileIssue(file('tuning.ori'),TUNING_FILE_EXTENSIONS)).toBeNull();
 expect(privateFileIssue(file('tuning.ori'),SUPPORT_EXTENSIONS)).toBe('type');
 expect(privateFileIssue(file('invoice.log'),CUSTOMER_DOCUMENT_EXTENSIONS)).toBe('type');
});

test('batch keeps successful uploads when one fails without automatic retry',async()=>{
 const files=[new File(['1'],'first.pdf'),new File(['2'],'second.pdf'),new File(['3'],'third.pdf')];
 const send=jest.fn(async(f,progress)=>{
  progress(55);
  if(f.name==='second.pdf')throw new Error('unavailable');
  progress(100);
  return {id:f.name};
 });
 const progress=jest.fn();
 const result=await uploadPrivateBatch(files,send,progress);
 expect(result.uploaded).toBe(2);
 expect(result.failed).toEqual([files[1]]);
 expect(send).toHaveBeenCalledTimes(3);
 expect(progress).toHaveBeenCalledWith(2,3,55);
});
