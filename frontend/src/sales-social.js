export const SOCIAL_CHANNELS=[['facebook','Facebook'],['instagram','Instagram'],['linkedin','LinkedIn'],['whatsapp','WhatsApp'],['email','Email'],['tiktok','TikTok']];

export const socialPostPayload=(editor)=>({
 product_id:editor.product_id,
 channels:editor.channels,
 language:editor.language,
 caption:editor.caption,
 hashtags:editor.hashtags.split(',').map(value=>value.trim()).filter(Boolean),
 asset_url:editor.asset_url,
 scheduled_at:editor.scheduled_at?new Date(editor.scheduled_at).toISOString():null,
 ...(editor.id?{revision:editor.revision}:{}),
});

export const socialProductPath=(product,language)=>product?`/${language==='el'?'el/':''}products/${encodeURIComponent(product.slug)}`:'#';

export const absoluteSocialLink=(path,origin)=>new URL(path,origin).toString();
