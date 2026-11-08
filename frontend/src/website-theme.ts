/* Site-wide public typography: trusted font IDs and bounded pixel/percentage settings only. */
import type {CSSProperties} from 'react';

export type SiteTheme={
 body_font:string;heading_font:string;body_size_px:number;small_size_px:number;
 heading_scale_percent:number;line_height_percent:number;section_spacing_px:number;
 card_radius_px:number;content_width_px:number;
};
export const WEBSITE_THEME_DEFAULTS:SiteTheme={
 body_font:'manrope',heading_font:'chakra',body_size_px:14,small_size_px:12,
 heading_scale_percent:100,line_height_percent:160,section_spacing_px:44,
 card_radius_px:5,content_width_px:1440,
};
export const WEBSITE_FONT_FAMILIES:Record<string,string>={
 manrope:"'Manrope','Noto Sans',sans-serif",
 chakra:"'Chakra Petch','Noto Sans',sans-serif",
 noto:"'Noto Sans',sans-serif",
 inter:"'Inter','Noto Sans',sans-serif",
 roboto:"'Roboto','Noto Sans',sans-serif",
};
const ranges:Record<string,[number,number]>={
 body_size_px:[12,20],small_size_px:[10,18],heading_scale_percent:[75,150],
 line_height_percent:[130,210],section_spacing_px:[16,120],
 card_radius_px:[0,28],content_width_px:[960,1800],
};
export function normalizeWebsiteTheme(raw:any):SiteTheme{
 const out={...WEBSITE_THEME_DEFAULTS};
 if(!raw||typeof raw!=='object'||Array.isArray(raw))return out;
 for(const key of ['body_font','heading_font'] as const)
  if(typeof raw[key]==='string'&&Object.prototype.hasOwnProperty.call(WEBSITE_FONT_FAMILIES,raw[key]))out[key]=raw[key];
 for(const [key,bounds] of Object.entries(ranges)){
  const candidate=raw[key];
  if(Number.isInteger(candidate)&&candidate>=bounds[0]&&candidate<=bounds[1])
   (out as any)[key]=candidate;
 }
 return out;
}
export function websiteThemeVariables(raw:any):CSSProperties{
 const t=normalizeWebsiteTheme(raw);
 const sizes:Record<string,number>={
  '2xs':Math.round(11*t.small_size_px/12),'xs':t.small_size_px,
  'sm':Math.round(13*t.small_size_px/12),'base':t.body_size_px,
  'md':Math.round(16*t.body_size_px/14),'lg':Math.round(18*t.body_size_px/14),
 };
 for(const [name,base] of Object.entries({
  xl:20,'2xl':24,'3xl':28,'4xl':32,'5xl':36,'6xl':40,'7xl':48,'8xl':56,'9xl':64,'10xl':72,
 }))sizes[name]=Math.round(base*t.heading_scale_percent/100);
 const css:Record<string,string>={
  '--font':WEBSITE_FONT_FAMILIES[t.body_font],
  '--heading':WEBSITE_FONT_FAMILIES[t.heading_font],
  '--site-line-height':String(t.line_height_percent/100),
  '--site-section-spacing':t.section_spacing_px+'px',
  '--site-card-radius':t.card_radius_px+'px',
  '--site-content-max':t.content_width_px+'px',
 };
 for(const [key,value] of Object.entries(sizes))css['--fs-'+key]=value+'px';
 return css as CSSProperties;
}
