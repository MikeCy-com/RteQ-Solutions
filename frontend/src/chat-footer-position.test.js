import {footerSafeChatBottom} from './chat-footer-position';

test('keeps the normal chat position away from the footer',()=>{
 expect(footerSafeChatBottom(800,820,860,18)).toBeNull();
 expect(footerSafeChatBottom(800,-250,-10,18)).toBeNull();
});
test('moves launcher above visible language and back to top buttons',()=>{
 expect(footerSafeChatBottom(800,735,775,18)).toBe(79);
 expect(footerSafeChatBottom(800,615,775,18)).toBe(199);
});
test('uses compact mobile base and clamps position in very small windows',()=>{
 expect(footerSafeChatBottom(640,550,615,10)).toBe(104);
 expect(footerSafeChatBottom(200,0,180,10)).toBe(126);
});
