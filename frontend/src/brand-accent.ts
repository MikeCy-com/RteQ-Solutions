/** Keep the legacy orange CMS setting visually compatible with the RTEQ amber refresh.
 * Other custom accent colours remain editable in the website CMS. */
export const RTEQ_AMBER='#FFA51B';
export function resolveRteqAccent(value?:string|null):string{
 const current=(value||'').trim();
 return !current||/^#f97316$/i.test(current)?RTEQ_AMBER:current;
}
