import {absoluteSocialLink,SOCIAL_CHANNELS,socialPostPayload,socialProductPath} from './sales-social';

test('social post payload carries only selected content and channels',()=>{
 const payload=socialPostPayload({product_id:'p1',channels:['instagram','linkedin'],language:'el',caption:'Νέο προϊόν',hashtags:'#RTEQ, diagnostics, ',account_ids:['account-1','account-2'],asset_url:'/approved/front.webp',scheduled_at:'2026-12-01T09:30',id:'post-1',revision:4});
 expect(payload).toEqual({product_id:'p1',channels:['instagram','linkedin'],account_ids:['account-1','account-2'],language:'el',caption:'Νέο προϊόν',hashtags:['#RTEQ','diagnostics'],asset_url:'/approved/front.webp',scheduled_at:new Date('2026-12-01T09:30').toISOString(),revision:4});
});

test('social preview paths are localized and product slug escaped',()=>{
 expect(socialProductPath({slug:'phoenix-smart'},'en')).toBe('/products/phoenix-smart');
 expect(socialProductPath({slug:'ecu tools'},'el')).toBe('/el/products/ecu%20tools');
 expect(socialProductPath(null,'en')).toBe('#');
});

test('only supported draft channels are offered',()=>{
 expect(SOCIAL_CHANNELS.map(([key])=>key)).toEqual(['facebook','instagram','linkedin','tiktok']);
});

test('channel campaign paths become absolute shareable site links',()=>{
 expect(absoluteSocialLink('/products/phoenix?utm_campaign=social_post_1','https://rteq.example')).toBe('https://rteq.example/products/phoenix?utm_campaign=social_post_1');
});
