import React from 'react';
import {RotateCcw,Type,SlidersHorizontal} from 'lucide-react';
import {WEBSITE_THEME_DEFAULTS,WEBSITE_FONT_FAMILIES,normalizeWebsiteTheme,websiteThemeVariables} from '../website-theme';
import '../cms-visual-builder.css';

type Props={value:any;onChange:(v:any)=>void;language:string};
type NumericKey='body_size_px'|'small_size_px'|'heading_scale_percent'|'line_height_percent'|'section_spacing_px'|'card_radius_px'|'content_width_px';
const fields:Record<NumericKey,{en:string;el:string;min:number;max:number;step:number;unit:string}>={
 body_size_px:{en:'Body text size',el:'Μέγεθος βασικού κειμένου',min:12,max:20,step:1,unit:'px'},
 small_size_px:{en:'Small text / labels',el:'Μικρό κείμενο / ετικέτες',min:10,max:18,step:1,unit:'px'},
 heading_scale_percent:{en:'Heading sizes',el:'Μεγέθη επικεφαλίδων',min:75,max:150,step:5,unit:'%'},
 line_height_percent:{en:'Text line height',el:'Ύψος γραμμής κειμένου',min:130,max:210,step:5,unit:'%'},
 section_spacing_px:{en:'Spacing between sections',el:'Απόσταση μεταξύ ενοτήτων',min:16,max:120,step:2,unit:'px'},
 card_radius_px:{en:'Card corner radius',el:'Στρογγύλεμα καρτών',min:0,max:28,step:1,unit:'px'},
 content_width_px:{en:'Content maximum width',el:'Μέγιστο πλάτος περιεχομένου',min:960,max:1800,step:20,unit:'px'},
};
const fontNames:Record<string,string>={manrope:'Manrope',chakra:'Chakra Petch',noto:'Noto Sans',inter:'Inter',roboto:'Roboto'};
export default function CmsDesignStudio({value,onChange,language}:Props){
 const theme=normalizeWebsiteTheme(value),el=language==='el';
 const update=(key:string,raw:any)=>onChange({...theme,[key]:raw});
 const font=(key:'body_font'|'heading_font',label:string)=><label className="cms-theme-control" key={key}>
  <strong>{label}</strong>
  <select data-testid={'cms-theme-'+key.replaceAll('_','-')} value={theme[key]} onChange={e=>update(key,e.target.value)}>
   {Object.keys(WEBSITE_FONT_FAMILIES).map(id=><option key={id} value={id}>{fontNames[id]}</option>)}
  </select>
 </label>;
 return <section className="cms-design-studio" data-testid="cms-design-studio">
  <header className="cms-design-head"><div><span><Type size={16}/>{el?'ΠΑΓΚΟΣΜΙΑ ΤΥΠΟΓΡΑΦΙΑ':'GLOBAL WEBSITE TYPOGRAPHY'}</span>
   <h2>{el?'Γραμματοσειρές, μεγέθη και αποστάσεις':'Fonts, sizes and spacing'}</h2>
   <p>{el?'Μία ρύθμιση για το δημόσιο site σε Ελληνικά και Αγγλικά. Δείτε τις αλλαγές πριν αποθηκεύσετε και στείλτε για έγκριση.':'One design system for every public page in English and Greek. Preview changes before saving and submitting for review.'}</p></div>
   <button type="button" className="btn secondary small" data-testid="cms-theme-reset" onClick={()=>onChange({...WEBSITE_THEME_DEFAULTS})}><RotateCcw size={15}/>{el?'Επαναφορά':'Reset to defaults'}</button>
  </header>
  <div className="cms-theme-controls">
   {font('heading_font',el?'Γραμματοσειρά επικεφαλίδων':'Heading font')}
   {font('body_font',el?'Γραμματοσειρά κειμένου':'Body font')}
   {(Object.entries(fields) as [NumericKey,typeof fields[NumericKey]][]).map(([key,setting])=><label className="cms-theme-control" key={key}>
    <strong>{el?setting.el:setting.en}</strong>
    <div className="cms-theme-slider-row"><input type="range" min={setting.min} max={setting.max} step={setting.step}
     data-testid={`cms-theme-${key.replaceAll('_','-')}`} value={theme[key]} onChange={e=>update(key,Number(e.target.value))}/>
     <span>{theme[key]}{setting.unit}</span>
    </div>
   </label>)}
  </div>
  <div className="cms-theme-preview" data-testid="cms-theme-preview" style={websiteThemeVariables(theme)}>
   <span className="cms-theme-preview-eyebrow"><SlidersHorizontal size={15}/>{el?'ΠΡΟΕΠΙΣΚΟΠΗΣΗ ΣΧΕΔΙΟΥ':'LIVE DESIGN PREVIEW'}</span>
   <h2>{el?'Λύσεις για σύγχρονα συνεργεία':'Solutions for modern workshops'}</h2>
   <p>{el?'Οι γραμματοσειρές και τα μεγέθη ενημερώνονται άμεσα στην προεπισκόπηση. Οι πελάτες βλέπουν τις αλλαγές μόνο μετά τη δημοσίευση.':'Typography and sizes update instantly in the preview. Visitors see changes only after the site draft is approved and published.'}</p>
   <div className="cms-theme-preview-cards"><article><strong>{el?'Διαγνωστικά εργαλεία':'Diagnostic tools'}</strong><p>{el?'Επαγγελματικός εξοπλισμός':'Professional equipment'}</p></article><article><strong>{el?'Τεχνική υποστήριξη':'Technical support'}</strong><p>{el?'Λύσεις και εξειδίκευση':'Solutions and expertise'}</p></article></div>
   <span className="cms-theme-preview-button">{el?'Δείτε τις υπηρεσίες':'Explore services'}</span>
  </div>
 </section>;
}
