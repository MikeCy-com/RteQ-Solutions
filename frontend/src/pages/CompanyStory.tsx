import React from 'react';
import {PublicLink as Link} from '../public-links';
import {ArrowRight,ArrowUpRight,CheckCircle2,FileCog,Headset,MonitorCog,ShoppingBag,Wallet,Workflow,GraduationCap,Wrench} from 'lucide-react';
import {useApp} from '../context';
import {PublicSEO} from './PublicV2';
import './company-story.css';

const story = {
 en: {
  overline:'WHO WE ARE',title:'Expert Automotive Electronic Solutions',
  introduction:'RTEQ Automotive Solutions Ltd brings advanced automotive diagnostics, professional equipment, technical support, training and online services together to help automotive professionals do more.',
  aboutTitle:'More than tools. A complete automotive partner.',
  about1:'Our story began with ImmoTools Cyprus, providing specialist tools, electronic programming, diagnostics and practical repair support. As our customers’ needs evolved, our services grew beyond tools alone.',
  about2:'Today, RTEQ combines carefully selected diagnostic equipment with technical expertise, training and online services. We help workshops broaden the work they can carry out and make the most of the technology they invest in.',
  newTitle:'Introducing RTEQ Automotive Solutions Ltd',
  newText:'ImmoTools Cyprus is evolving into RTEQ Solutions. This is more than a new name or a new logo: it reflects a significant investment in the way we deliver our services, support our customers and develop our own technology.',
  rebrandLink:'Discover our rebranding journey',
  founderEyebrow:'ABOUT THE FOUNDER',founderTitle:'Antonis Aresti, Founder & CEO',
  founderText:'Antonis Aresti founded ImmoTools Cyprus with a passion for automotive electronics and a practical approach to helping technicians solve demanding problems. Today, as Founder & CEO of RTEQ Automotive Solutions Ltd, he leads its expansion into professional equipment, training, support and connected online services.',
  founderLink:'Read why ImmoTools became RTEQ',
  solutionsTitle:'Professional services, working together',
  solutionsText:'From specialist ECU file services and remote technical support to professional diagnostic equipment, licensing and the management of service requests, our goal is to make every interaction easier to manage.',
  osEyebrow:'THE NEXT STEP',osTitle:'One platform. A more connected experience.',
  osText:'Instead of relying on several separate systems for different tasks, we are investing in RTEQ OS: our own integrated platform that brings customer accounts, orders, services, tools, licences, communication and business workflows together.',
  osLink:'Explore the vision behind RTEQ OS',
  contact:'Contact our team',
  back:'Back to About Us',
  transitionEyebrow:'OUR EVOLUTION',transitionTitle:'From ImmoTools Cyprus to RTEQ Solutions',
  transitionLead:'A new identity built on the expertise and relationships that came before it — and a major step toward a more unified customer experience.',
  originTitle:'Where we started',originText:'ImmoTools Cyprus began by supplying specialist automotive diagnostic and programming tools, electronic repair solutions and practical help for technicians. The name reflected the business at the time. As customers began relying on us for more, we developed dedicated technical support, training and online services alongside the equipment we supplied.',
  whyTitle:'Why we decided to rebrand',whyText:'Antonis decided the name ImmoTools no longer reflected what the company had become. RTEQ Automotive Solutions Ltd describes a much wider mission: supplying the best possible professional diagnostic equipment while supporting customers with training, expert help and, above all, online services. The rebrand marks an investment in a complete business ecosystem, not just a visual change.',
  beforeLabel:'THE PREVIOUS EXPERIENCE',beforeTitle:'Separate software, separate steps',beforeText:'Customers often needed different software or communication channels for different services: submitting files, arranging remote assistance, checking orders, managing purchased tools or requesting support. Moving between them took time and made organization more complicated.',
  afterLabel:'THE RTEQ DIRECTION',afterTitle:'One connected RTEQ OS',afterText:'RTEQ OS is being developed as a central place to access RTEQ services and manage the related activity. Its goal is to make requests, communication, purchases, records and account information more organized, visible and accessible.',
  osSectionTitle:'What RTEQ OS brings together',
  osSectionLead:'A unified digital experience for our customers and our team, with capabilities introduced and expanded as the platform evolves.',
  benefitsTitle:'What this means for our customers',
  benefits:[
   'One account and a consistent place to access RTEQ services.',
   'Clearer visibility of service requests, order progress and communication.',
   'Easier organization of purchased tools, updates, licences and support.',
   'More convenient access to invoices, receipts and account information as supported modules become available.',
   'Less switching between disconnected applications and processes.'
  ],
  commitmentTitle:'The same commitment. A stronger foundation.',
  commitmentText:'Our goal is to help every customer take on a wider range of automotive work through excellent diagnostic tools, training and hands-on support. The ImmoTools Cyprus experience and relationships remain at the heart of RTEQ Solutions, while RTEQ OS provides the foundation for a more connected way of working.',
  signIn:'Customer login',services:'Explore our services',
  features:[
   ['File services','Submit tuning and ECU files, follow technician responses and keep the work within its original order.'],
   ['Remote support','Request remote technical sessions and follow their progress through your customer account.'],
   ['Shop and orders','Find professional equipment, purchases and order information in one connected experience.'],
   ['Tools and licences','Organize purchased tools, software updates and technical-support licences.'],
   ['Wallet and points','Manage supported point-based services and related account activity.'],
   ['Business records','Bring account documents, invoices, receipts and service history into a more organized workflow.']
  ],
  pathway1:'The company begins as ImmoTools Cyprus',pathway2:'The business evolves into RTEQ Solutions',pathway3:'RTEQ OS connects the customer experience'
 },
 el: {
  overline:'ΠΟΙΟΙ ΕΙΜΑΣΤΕ',title:'Εξειδικευμένες Λύσεις Ηλεκτρονικών Αυτοκινήτου',
  introduction:'Η RTEQ Automotive Solutions Ltd συνδυάζει σύγχρονα διαγνωστικά, επαγγελματικό εξοπλισμό, τεχνική υποστήριξη, εκπαίδευση και διαδικτυακές υπηρεσίες, ώστε οι επαγγελματίες του αυτοκινήτου να μπορούν να κάνουν περισσότερα.',
  aboutTitle:'Περισσότερο από εργαλεία. Ένας ολοκληρωμένος συνεργάτης.',
  about1:'Η πορεία μας ξεκίνησε με την ImmoTools Cyprus, προσφέροντας εξειδικευμένα εργαλεία, ηλεκτρονικό προγραμματισμό, διάγνωση και πρακτικές λύσεις επισκευής. Καθώς οι ανάγκες των πελατών μας εξελίσσονταν, οι υπηρεσίες μας ξεπέρασαν τον αρχικό τομέα των εργαλείων.',
  about2:'Σήμερα η RTEQ συνδυάζει επιλεγμένο διαγνωστικό εξοπλισμό με τεχνογνωσία, εκπαίδευση και online υπηρεσίες. Βοηθάμε τα συνεργεία να διευρύνουν το εύρος των εργασιών τους και να αξιοποιούν καλύτερα την τεχνολογία τους.',
  newTitle:'Γνωρίστε τη RTEQ Automotive Solutions Ltd',
  newText:'Η ImmoTools Cyprus εξελίσσεται σε RTEQ Solutions. Δεν πρόκειται απλώς για νέα ονομασία ή λογότυπο, αλλά για μια σημαντική επένδυση στον τρόπο με τον οποίο παρέχουμε υπηρεσίες, υποστηρίζουμε τους πελάτες και αναπτύσσουμε τη δική μας τεχνολογία.',
  rebrandLink:'Ανακαλύψτε την πορεία της μετονομασίας μας',
  founderEyebrow:'Ο ΙΔΡΥΤΗΣ ΜΑΣ',founderTitle:'Αντώνης Αρέστη, Ιδρυτής & CEO',
  founderText:'Ο Αντώνης Αρέστη ίδρυσε την ImmoTools Cyprus με πάθος για τα ηλεκτρονικά αυτοκινήτων και προσήλωση στην πρακτική υποστήριξη των τεχνικών. Σήμερα, ως Ιδρυτής και CEO της RTEQ Automotive Solutions Ltd, καθοδηγεί την εξέλιξη της εταιρείας στον επαγγελματικό εξοπλισμό, την εκπαίδευση, την υποστήριξη και τις συνδεδεμένες διαδικτυακές υπηρεσίες.',
  founderLink:'Γιατί η ImmoTools έγινε RTEQ',
  solutionsTitle:'Επαγγελματικές υπηρεσίες, σε μια ενιαία εμπειρία',
  solutionsText:'Από υπηρεσίες αρχείων ECU και απομακρυσμένη τεχνική υποστήριξη μέχρι διαγνωστικό εξοπλισμό, άδειες χρήσης και διαχείριση αιτημάτων, στόχος μας είναι κάθε συνεργασία να γίνεται πιο απλή.',
  osEyebrow:'ΤΟ ΕΠΟΜΕΝΟ ΒΗΜΑ',osTitle:'Μία πλατφόρμα. Μία πιο συνδεδεμένη εμπειρία.',
  osText:'Αντί να απαιτούνται πολλά ξεχωριστά συστήματα για διαφορετικές εργασίες, επενδύουμε στο RTEQ OS: τη δική μας ολοκληρωμένη πλατφόρμα που συνδέει λογαριασμούς πελατών, παραγγελίες, υπηρεσίες, εργαλεία, άδειες, επικοινωνία και επιχειρησιακές διαδικασίες.',
  osLink:'Γνωρίστε το όραμα του RTEQ OS',
  contact:'Επικοινωνήστε μαζί μας',
  back:'Επιστροφή στο Ποιοι είμαστε',
  transitionEyebrow:'Η ΕΞΕΛΙΞΗ ΜΑΣ',transitionTitle:'Από την ImmoTools Cyprus στη RTEQ Solutions',
  transitionLead:'Μια νέα ταυτότητα που βασίζεται στην εμπειρία και τις σχέσεις που χτίσαμε — και ένα σημαντικό βήμα προς μια ενιαία εμπειρία εξυπηρέτησης.',
  originTitle:'Από πού ξεκινήσαμε',originText:'Η ImmoTools Cyprus ξεκίνησε προσφέροντας εξειδικευμένα διαγνωστικά και εργαλεία προγραμματισμού, λύσεις ηλεκτρονικών επισκευών και πρακτική βοήθεια στους τεχνικούς. Η ονομασία εξέφραζε την αρχική δραστηριότητα. Σταδιακά προσθέσαμε τεχνική υποστήριξη, εκπαίδευση και online υπηρεσίες μαζί με τον εξοπλισμό που διαθέτουμε.',
  whyTitle:'Γιατί αποφασίσαμε την αλλαγή',whyText:'Ο Αντώνης αποφάσισε ότι η επωνυμία ImmoTools δεν περιέγραφε πλέον το εύρος της εταιρείας. Η RTEQ Automotive Solutions Ltd εκφράζει έναν ευρύτερο στόχο: να προσφέρει κορυφαίο επαγγελματικό διαγνωστικό εξοπλισμό με εκπαίδευση, εξειδικευμένη υποστήριξη και, κυρίως, διαδικτυακές υπηρεσίες. Η αλλαγή σηματοδοτεί επένδυση σε ένα ολοκληρωμένο οικοσύστημα και όχι μόνο νέα οπτική ταυτότητα.',
  beforeLabel:'Η ΠΡΟΗΓΟΥΜΕΝΗ ΕΜΠΕΙΡΙΑ',beforeTitle:'Διαφορετικά λογισμικά, ξεχωριστές διαδικασίες',beforeText:'Οι πελάτες συχνά χρησιμοποιούσαν διαφορετικές εφαρμογές ή τρόπους επικοινωνίας για αποστολή αρχείων, απομακρυσμένη βοήθεια, παραγγελίες, διαχείριση εργαλείων και τεχνική υποστήριξη. Αυτό δυσκόλευε την οργάνωση και απαιτούσε περισσότερο χρόνο.',
  afterLabel:'Η ΝΕΑ ΚΑΤΕΥΘΥΝΣΗ',afterTitle:'Ένα ενιαίο RTEQ OS',afterText:'Το RTEQ OS αναπτύσσεται ως κεντρικό περιβάλλον πρόσβασης στις υπηρεσίες της RTEQ. Στόχος είναι τα αιτήματα, η επικοινωνία, οι αγορές, τα αρχεία και τα στοιχεία λογαριασμού να είναι πιο οργανωμένα και εύκολα προσβάσιμα.',
  osSectionTitle:'Τι συγκεντρώνει το RTEQ OS',
  osSectionLead:'Μια ενιαία ψηφιακή εμπειρία για πελάτες και προσωπικό, με δυνατότητες που προστίθενται και εξελίσσονται σταδιακά.',
  benefitsTitle:'Τι σημαίνει αυτό για τους πελάτες μας',
  benefits:[
   'Ένας λογαριασμός με ενιαία πρόσβαση στις υπηρεσίες της RTEQ.',
   'Καλύτερη εικόνα αιτημάτων, εξέλιξης παραγγελιών και επικοινωνίας.',
   'Πιο εύκολη οργάνωση εργαλείων, ενημερώσεων, αδειών και υποστήριξης.',
   'Ευκολότερη πρόσβαση σε τιμολόγια, αποδείξεις και στοιχεία λογαριασμού όταν είναι διαθέσιμες οι σχετικές ενότητες.',
   'Λιγότερη εναλλαγή μεταξύ ασύνδετων εφαρμογών και διαδικασιών.'
  ],
  commitmentTitle:'Η ίδια αφοσίωση. Πιο ισχυρές βάσεις.',
  commitmentText:'Στόχος μας είναι οι πελάτες μας να μπορούν να αναλαμβάνουν περισσότερες εργασίες με ποιοτικό διαγνωστικό εξοπλισμό, εκπαίδευση και άμεση τεχνική υποστήριξη. Η εμπειρία και οι σχέσεις της ImmoTools Cyprus παραμένουν στην καρδιά της RTEQ Solutions, ενώ το RTEQ OS δημιουργεί τη βάση για έναν πιο ενιαίο τρόπο εργασίας.',
  signIn:'Σύνδεση πελάτη',services:'Δείτε τις υπηρεσίες',
  features:[
   ['Υπηρεσίες αρχείων','Αποστολή αρχείων ECU, απαντήσεις τεχνικών και διαχείριση μέσα στην ίδια παραγγελία.'],
   ['Απομακρυσμένη υποστήριξη','Αίτημα τεχνικής συνεδρίας και παρακολούθηση της εξέλιξής του από τον λογαριασμό πελάτη.'],
   ['Κατάστημα και παραγγελίες','Επαγγελματικός εξοπλισμός, αγορές και πληροφορίες παραγγελιών σε μία εμπειρία.'],
   ['Εργαλεία και άδειες','Οργάνωση αγορασμένων εργαλείων, ενημερώσεων λογισμικού και αδειών υποστήριξης.'],
   ['Πορτοφόλι και πόντοι','Διαχείριση υπηρεσιών που βασίζονται σε πόντους και των σχετικών κινήσεων.'],
   ['Επιχειρησιακά αρχεία','Οργάνωση εγγράφων, τιμολογίων, αποδείξεων και ιστορικού υπηρεσιών.']
  ],
  pathway1:'Η αρχή ως ImmoTools Cyprus',pathway2:'Η εξέλιξη σε RTEQ Solutions',pathway3:'Το RTEQ OS ενώνει την εμπειρία του πελάτη'
 }
};

const productIcons = [FileCog,Headset,ShoppingBag,MonitorCog,Wallet,Workflow];

export const AboutPage=()=>{
 const{language}=useApp();const copy=story[language==='el'?'el':'en'];const greek=language==='el';
 const pillars = greek ? [
  ['Διαγνωστικός εξοπλισμός','Επιλεγμένα επαγγελματικά εργαλεία που διευρύνουν τις δυνατότητες κάθε συνεργείου.'],
  ['Εκπαίδευση & υποστήριξη','Τεχνογνωσία, καθοδήγηση και πρακτική βοήθεια στην καθημερινή εργασία.'],
  ['Διαδικτυακές υπηρεσίες','Εξειδικευμένες υπηρεσίες αρχείων και τεχνική συνεργασία μέσα από ψηφιακές λύσεις.']
 ] : [
  ['Diagnostic equipment','Carefully selected professional tools that expand what a workshop can do.'],
  ['Training & support','The knowledge, guidance and practical help technicians need day to day.'],
  ['Online services','Specialist file services and technical collaboration through digital solutions.']
 ];
 return <main className="company-story about-story"><PublicSEO/>
  <section className="about-new-hero">
   <div className="about-new-copy"><span className="story-kicker">{copy.overline} · RTEQ AUTOMOTIVE SOLUTIONS LTD</span><h1>{greek?'Λύσεις αυτοκινήτου που σας πάνε μπροστά.':'Automotive solutions that move you forward.'}</h1><p className="story-lead">{copy.introduction}</p><div className="story-actions"><Link className="story-button story-button-primary" to="/services">{copy.services}<ArrowRight size={17}/></Link><Link className="story-button story-button-secondary" to="/contact">{copy.contact}</Link></div></div>
   <div className="about-new-image"><img src="/brand/workshop-hero.jpg" alt={greek?'Τεχνολογία και επαγγελματικές λύσεις αυτοκινήτου':'Automotive technology and workshop solutions'}/><span>RTEQ · AUTOMOTIVE SOLUTIONS</span></div>
  </section>
  <section className="about-new-identity story-section"><div className="about-identity-header"><span className="story-kicker">{greek?'Η ΕΤΑΙΡΕΙΑ ΜΑΣ':'OUR COMPANY'}</span><h2>{copy.aboutTitle}</h2><p>{copy.about1}</p><p>{copy.about2}</p></div><div className="about-pillars">{pillars.map(([title,desc],i)=>{const Icon=[Wrench,GraduationCap,MonitorCog][i];return <article className="about-pillar" key={title}><Icon size={26} aria-hidden="true"/><h3>{title}</h3><p>{desc}</p></article>;})}</div></section>
  <section className="about-founder-feature story-section"><div className="about-founder-photo"><img src="/brand/antonis-aresti.webp" alt={greek?'Αντώνης Αρέστη, Ιδρυτής και CEO της RTEQ':'Antonis Aresti, Founder and CEO of RTEQ'} loading="lazy"/><span>{greek?'ΙΔΡΥΤΗΣ & CEO':'FOUNDER & CEO'}</span></div><div className="about-founder-copy"><span className="story-kicker">{copy.founderEyebrow}</span><h2>{copy.founderTitle}</h2><p>{copy.founderText}</p><div className="about-founder-vision"><span>{greek?'ΤΟ ΟΡΑΜΑ':'THE VISION'}</span><p>{greek?'Να διαθέτουμε τα καλύτερα διαγνωστικά και μηχανήματα, ώστε οι πελάτες μας να μπορούν να αναλαμβάνουν περισσότερες εργασίες με εκπαίδευση και τεχνική υποστήριξη.':'To provide excellent diagnostic tools and equipment so customers can expand the work they offer, supported by training and technical expertise.'}</p></div><Link className="story-text-link" to="/our-evolution">{copy.founderLink}<ArrowUpRight size={18}/></Link></div></section>
  <section className="about-rebrand-preview story-section"><div className="about-rebrand-logos"><div className="about-old-brand"><img src="/brand/immotools-legacy.svg" alt="ImmoTools Cyprus"/></div><ArrowRight size={24} aria-hidden="true"/><div className="about-new-brand"><img src="/brand/rteq-logo.svg" alt="RTEQ Solutions"/></div></div><div className="about-rebrand-copy"><span className="story-kicker">{greek?'Η ΕΞΕΛΙΞΗ ΜΑΣ':'OUR EVOLUTION'}</span><h2>{greek?'Μια νέα επωνυμία για μια μεγαλύτερη αποστολή.':'A new name for a bigger mission.'}</h2><p>{greek?'Η ImmoTools Cyprus εξελίχθηκε σε RTEQ Solutions επειδή οι υπηρεσίες μας δεν περιορίζονται πια στα εργαλεία. Ανακαλύψτε πώς ξεκινήσαμε, την απόφαση του ιδρυτή μας και τα προβλήματα που φιλοδοξεί να λύσει το RTEQ OS.':'ImmoTools Cyprus became RTEQ Solutions because our work now reaches far beyond tools. Discover how we started, the founder’s decision to rebrand and the problems RTEQ OS is designed to solve.'}</p><Link className="story-button story-button-primary" to="/our-evolution">{greek?'Διαβάστε την ιστορία της μετονομασίας':'Explore the full rebranding story'}<ArrowRight size={17}/></Link></div></section>
 </main>;
};

export const RebrandPage=()=>{
 const{language}=useApp();const copy=story[language==='el'?'el':'en'];
 return <main className="company-story rebrand-story"><PublicSEO/>
  <section className="story-rebrand-hero story-section"><Link to="/company" className="story-back">← {copy.back}</Link><span className="story-kicker">{copy.transitionEyebrow}</span><h1>{copy.transitionTitle}</h1><p className="story-lead">{copy.transitionLead}</p><div className="story-transition"><div className="story-transition-logo story-old"><img src="/brand/immotools-legacy.svg" alt="ImmoTools Cyprus"/></div><ArrowRight size={36} aria-label="Evolved into"/><div className="story-transition-logo story-new"><img src="/brand/rteq-logo.svg" alt="RTEQ Solutions"/></div></div></section>
  <section className="story-split story-section"><div><span className="story-kicker">01 — IMMO TOOLS CYPRUS</span><h2>{copy.originTitle}</h2></div><p>{copy.originText}</p></section>
  <section className="story-split story-section story-light"><div><span className="story-kicker">02 — RTEQ SOLUTIONS</span><h2>{copy.whyTitle}</h2></div><p>{copy.whyText}</p></section>
  <section className="story-ceo-decision story-section"><div><span className="story-kicker">{language==='el'?'Η ΑΠΟΦΑΣΗ ΤΟΥ ΙΔΡΥΤΗ':'THE FOUNDER’S DECISION'}</span><h2>{language==='el'?'Γιατί επιλέξαμε το όνομα Automotive Solutions':'Why Automotive Solutions is the right name'}</h2><p>{language==='el'?'Σύμφωνα με τον Αντώνη Αρέστη, η εταιρεία έχει ξεπεράσει τον αρχικό της χαρακτήρα ως προμηθευτής εργαλείων. Η μετονομασία αντικατοπτρίζει την ανάπτυξη της τεχνικής υποστήριξης, της εκπαίδευσης και ιδιαίτερα των online υπηρεσιών.':'As Antonis Aresti explains, the company has moved beyond its origins as a tools supplier. The new name reflects a stronger focus on support, training and especially online services.'}</p><blockquote>{language==='el'?'«Στόχος πλέον της εταιρείας είναι να διαθέτει τα καλύτερα διαγνωστικά και μηχανήματα, έτσι ώστε ο πελάτης να έχει μεγαλύτερο εύρος εργασιών μέσα από εκπαίδευση και υποστήριξη.»':'“Our goal is to provide the best diagnostic tools and equipment, helping customers expand the range of work they can undertake through training and support.”'}</blockquote><small>{copy.founderTitle}</small></div><img src="/brand/antonis-aresti.webp" alt={copy.founderTitle} loading="lazy"/></section>
  <section className="story-section story-compare"><div className="story-compare-card story-before"><span className="story-kicker">{copy.beforeLabel}</span><h2>{copy.beforeTitle}</h2><p>{copy.beforeText}</p></div><div className="story-compare-card story-after"><span className="story-kicker">{copy.afterLabel}</span><h2>{copy.afterTitle}</h2><p>{copy.afterText}</p></div></section>
  <section className="story-problems story-section"><div className="story-section-heading"><span className="story-kicker">{language==='el'?'ΤΙ ΑΛΛΑΖΕΙ ΓΙΑ ΤΟΝ ΠΕΛΑΤΗ':'WHAT CHANGES FOR THE CUSTOMER'}</span><h2>{language==='el'?'Τα πραγματικά προβλήματα που θέλουμε να λύνουμε':'The practical problems we set out to solve'}</h2><p>{language==='el'?'Η αλλαγή επωνυμίας αντικατοπτρίζει τον τρόπο που υποστηρίζουμε τους επαγγελματίες του αυτοκινήτου — πριν, κατά και μετά την αγορά.':'Our new identity reflects how we support automotive professionals before, during and after a purchase.'}</p></div><div className="story-problem-grid">{(language==='el'?[
   ['Εξοπλισμός χωρίς αξιοποίηση','Ένα καλό διαγνωστικό από μόνο του δεν αρκεί. Προσφέρουμε επιλεγμένο εξοπλισμό μαζί με εκπαίδευση και πρακτική τεχνική καθοδήγηση.'],
   ['Εξειδικευμένες εργασίες χωρίς υποστήριξη','Η πρόσβαση σε τεχνική βοήθεια, απομακρυσμένες υπηρεσίες και εξυπηρέτηση αρχείων βοηθά τα συνεργεία να αναλαμβάνουν περισσότερες εργασίες.'],
   ['Πολλές ασύνδετες εφαρμογές','Το RTEQ OS αναπτύσσεται για να οργανώνει αιτήματα, παραγγελίες, εργαλεία, άδειες και επικοινωνία μέσα από ένα περιβάλλον.']
  ]:[
   ['Equipment without guidance','A powerful diagnostic tool is only part of the solution. We pair selected equipment with training and practical technical advice.'],
   ['Specialist work without backup','Access to expert help, remote services and file services gives workshops the support to take on a broader range of jobs.'],
   ['Too many disconnected systems','RTEQ OS is being developed to bring service requests, orders, tools, licences and communication into one organized environment.']
  ]).map(([title,body],i)=><article key={title}><span>0{i+1}</span><h3>{title}</h3><p>{body}</p></article>)}</div></section>
  <section className="story-os-features story-section"><div className="story-section-heading"><span className="story-kicker">RTEQ OS</span><h2>{copy.osSectionTitle}</h2><p>{copy.osSectionLead}</p></div><div className="story-feature-grid">{copy.features.map(([heading,desc],index)=>{const Icon=productIcons[index];return <article className="story-feature" key={heading}><div className="story-feature-icon"><Icon size={23}/></div><h3>{heading}</h3><p>{desc}</p></article>;})}</div></section>
  <section className="story-benefits story-section"><div><span className="story-kicker">CUSTOMER EXPERIENCE</span><h2>{copy.benefitsTitle}</h2><ul>{copy.benefits.map(value=><li key={value}><CheckCircle2 size={19}/><span>{value}</span></li>)}</ul></div><div className="story-pathway"><div><span>01</span>{copy.pathway1}</div><div><span>02</span>{copy.pathway2}</div><div><span>03</span>{copy.pathway3}</div></div></section>
  <section className="story-last-section story-section"><div><span className="story-kicker">IMMO TOOLS → RTEQ SOLUTIONS</span><h2>{copy.commitmentTitle}</h2><p>{copy.commitmentText}</p></div><div className="story-actions"><Link className="story-button story-button-primary" to="/login">{copy.signIn}<ArrowRight size={17}/></Link><Link className="story-button story-button-secondary" to="/services">{copy.services}</Link></div></section>
 </main>;
};
