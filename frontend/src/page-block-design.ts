/** Controlled per-block design choices shared by CRM preview and public renderer. */
export const BLOCK_DESIGN_DEFAULTS={
 background:'paper',alignment:'left',padding:'normal',
 heading_size:'normal',body_size:'normal',columns:3,
} as const;
export function normalizeBlockDesign(value:any){
 const safe:any={...BLOCK_DESIGN_DEFAULTS};
 if(!value||typeof value!=='object'||Array.isArray(value))return safe;
 const choices:any={
  background:['paper','white','ink','accent'],
  alignment:['left','center'],padding:['compact','normal','spacious'],
  heading_size:['small','normal','large'],body_size:['small','normal','large'],
 };
 for(const [key,allowed] of Object.entries(choices)){
  if(typeof value[key]==='string'&&(allowed as string[]).includes(value[key]))safe[key]=value[key];
 }
 if(Number.isInteger(value.columns)&&value.columns>=1&&value.columns<=4)safe.columns=value.columns;
 return safe;
}
export function blockDesignClasses(value:any){
 const v=normalizeBlockDesign(value);
 return ['page-design-bg-'+v.background,'page-design-align-'+v.alignment,
  'page-design-padding-'+v.padding,'page-design-heading-'+v.heading_size,
  'page-design-body-'+v.body_size,'page-design-cols-'+v.columns].join(' ');
}
