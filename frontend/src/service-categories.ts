import {Car,Ship,Truck,Wrench} from 'lucide-react';

export type LocalizedText={en:string;el:string};
export type ServiceCategory={id:string;name?:LocalizedText;title?:LocalizedText;summary?:LocalizedText;details?:LocalizedText[];image?:string;icon?:string;enabled?:boolean};

const tr=(en:string,el:string):LocalizedText=>({en,el});

export const SERVICE_CATEGORY_DEFAULTS:Record<string,{title:LocalizedText;summary:LocalizedText;icon:string;details:LocalizedText[]}>= {
 cars:{title:tr('Cars','Αυτοκίνητα'),summary:tr('Technology and technical support for passenger cars, from diagnostics to control-unit work.','Τεχνολογία και τεχνική υποστήριξη για επιβατικά οχήματα, από τη διάγνωση έως την εργασία σε μονάδες ελέγχου.'),icon:'car',details:[tr('Automotive diagnostics and programming tools','Εργαλεία διάγνωσης και προγραμματισμού αυτοκινήτων'),tr('ECU file-service requests and order tracking','Αιτήματα υπηρεσίας αρχείων ECU και παρακολούθηση παραγγελίας'),tr('Technical support for compatible workshop equipment','Τεχνική υποστήριξη για συμβατό εξοπλισμό συνεργείου')]},
 marine:{title:tr('Marine','Θαλάσσια οχήματα'),summary:tr('Workshop technology and service guidance for marine engines and electronic control systems.','Τεχνολογία συνεργείου και καθοδήγηση υπηρεσιών για ναυτικούς κινητήρες και ηλεκτρονικά συστήματα ελέγχου.'),icon:'ship',details:[tr('Marine-compatible diagnostic equipment enquiries','Ερωτήσεις για διαγνωστικό εξοπλισμό συμβατό με θαλάσσια οχήματα'),tr('Engine and control-unit information review','Έλεγχος πληροφοριών κινητήρα και μονάδων ελέγχου'),tr('Specialist support matched to the equipment in use','Εξειδικευμένη υποστήριξη ανάλογα με τον διαθέσιμο εξοπλισμό')]},
 motorcycles:{title:tr('Motorcycles','Μοτοσυκλέτες'),summary:tr('Diagnostic and programming support for motorcycle workshops and technicians.','Υποστήριξη διάγνωσης και προγραμματισμού για συνεργεία και τεχνικούς μοτοσυκλετών.'),icon:'wrench',details:[tr('Motorcycle diagnostics and service tools','Εργαλεία διάγνωσης και συντήρησης μοτοσυκλετών'),tr('Vehicle-specific compatibility enquiries','Ερωτήσεις συμβατότητας ανά όχημα'),tr('Technical guidance for workshop setup','Τεχνική καθοδήγηση για εξοπλισμό συνεργείου')]},
 trucks:{title:tr('Commercial vehicles','Επαγγελματικά οχήματα'),summary:tr('Diagnostic solutions and support for commercial vehicle service environments.','Λύσεις διάγνωσης και υποστήριξη για περιβάλλοντα συντήρησης επαγγελματικών οχημάτων.'),icon:'truck',details:[tr('Commercial vehicle diagnostic equipment','Διαγνωστικός εξοπλισμός επαγγελματικών οχημάτων'),tr('Control-unit and vehicle coverage enquiries','Ερωτήσεις κάλυψης μονάδων ελέγχου και οχημάτων'),tr('Workshop software and product guidance','Καθοδήγηση για λογισμικό και προϊόντα συνεργείου')]},
 agricultural:{title:tr('Agricultural vehicles','Γεωργικά οχήματα'),summary:tr('Diagnostic tools and technical guidance for agricultural vehicle workshops.','Διαγνωστικά εργαλεία και τεχνική καθοδήγηση για συνεργεία γεωργικών οχημάτων.'),icon:'truck',details:[tr('Agricultural vehicle system coverage enquiries','Ερωτήσεις κάλυψης συστημάτων γεωργικών οχημάτων'),tr('Diagnostic equipment recommendations','Προτάσεις διαγνωστικού εξοπλισμού'),tr('Technical support for workshop equipment','Τεχνική υποστήριξη για εξοπλισμό συνεργείου')]}
};

export const SERVICE_CATEGORY_ICON_OPTIONS=['car','ship','truck','wrench'] as const;
const icons:Record<string,any>={car:Car,ship:Ship,truck:Truck,wrench:Wrench};

export function serviceCategoryContent(row:ServiceCategory){
 const fallback=SERVICE_CATEGORY_DEFAULTS[row.id];
 return {
  ...row,
  title:row.title||row.name||fallback?.title||tr(row.id.replaceAll('-',' ').replace(/\b\w/g,c=>c.toUpperCase()),row.id),
  summary:row.summary||fallback?.summary||tr('Explore RTEQ solutions and technical support for this vehicle area.','Ανακαλύψτε λύσεις RTEQ και τεχνική υποστήριξη για αυτή την κατηγορία οχημάτων.'),
  details:row.details?.length?row.details:fallback?.details||[],
  icon:icons[row.icon||fallback?.icon||'wrench']||Wrench,
  image:row.image||''
 };
}

export function serviceCategoryEditorDefaults(row:ServiceCategory){
 const resolved=serviceCategoryContent(row);
 return {...row,name:resolved.title,summary:resolved.summary,details:resolved.details,icon:row.icon||SERVICE_CATEGORY_DEFAULTS[row.id]?.icon||'wrench',enabled:row.enabled!==false};
}
