import {supportedImageFile} from './image-upload';

test('accepts normal JPEG PNG and WebP files',()=>{
 for(const type of ['image/jpeg','image/png','image/webp']){
  expect(supportedImageFile({name:'photo',type,size:1200})).toBe(true);
 }
});

test('accepts an image extension when the browser omits MIME information',()=>{
 for(const name of ['image.jpg','image.JPEG','image.PNG','image.webp']){
  expect(supportedImageFile({name,type:'',size:1000})).toBe(true);
 }
});

test('rejects unsupported MIME, size, and misleading names',()=>{
 expect(supportedImageFile({name:'image.jpg',type:'application/pdf',size:1000})).toBe(false);
 expect(supportedImageFile({name:'document.gif',type:'',size:1000})).toBe(false);
 expect(supportedImageFile({name:'image.webp',type:'',size:0})).toBe(false);
 expect(supportedImageFile({name:'photo.png',type:'image/png',size:11},10)).toBe(false);
 expect(supportedImageFile({name:'photo.png',type:'image/png',size:4*1024*1024+1},4*1024*1024)).toBe(false);
});
