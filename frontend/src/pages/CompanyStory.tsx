import React from 'react';
import {PublicLink as Link} from '../public-links';
import {ArrowRight,ArrowUpRight,Building2,CheckCircle2,Cpu,FileCog,Headset,MonitorCog,ShoppingBag,Users,Wallet,Workflow} from 'lucide-react';
import {useApp} from '../context';
import {PublicSEO} from './PublicV2';
import './company-story.css';

const story = {
 en: {
  overline:'WHO WE ARE',title:'Expert Automotive Electronic Solutions',
  introduction:'RTEQ Automotive Solutions Ltd is the next chapter of ImmoTools Cyprus. We bring together practical automotive electronics expertise, specialist technical services, professional equipment and a growing digital platform built around our customers.',
  aboutTitle:'Built on experience. Driven by progress.',
  about1:'Our roots are in ImmoTools Cyprus, where we built our reputation through automotive electronic programming, diagnostics, repairs and direct support for the professionals who depend on these technologies every day.',
  about2:'Modern vehicles demand increasingly sophisticated expertise. Our technicians and programmers bring hands-on knowledge to every case, continually developing their skills as vehicle systems, security technology and workshop requirements evolve.',
  newTitle:'Introducing RTEQ Automotive Solutions Ltd',
  newText:'ImmoTools Cyprus is evolving into RTEQ Solutions. This is more than a new name or a new logo: it reflects a significant investment in the way we deliver our services, support our customers and develop our own technology.',
  rebrandLink:'Discover our rebranding journey',
  founderEyebrow:'ABOUT THE FOUNDER',founderTitle:'Antonis Aresti, Founder & CEO',
  founderText:'Antonis Aresti founded ImmoTools Cyprus with a clear focus on automotive electronics, programming and reliable technical assistance. Working closely with technicians and automotive businesses, he developed the company around practical problem-solving, professional service and long-term customer relationships. Today, Antonis leads its evolution into RTEQ Automotive Solutions Ltd, bringing that experience into an ambitious new chapter: RTEQ Solutions and the development of RTEQ OS, a connected software environment designed for the future of automotive service.',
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
  originTitle:'Where we started',originText:'ImmoTools Cyprus was created to provide automotive professionals with specialist electronic programming, diagnostics, repair solutions, tools and knowledgeable support. Over time, those services expanded — and so did the number of different applications and channels customers needed to work with us.',
  whyTitle:'Why we decided to rebrand',whyText:'The move to RTEQ Solutions reflects a broader vision for the business. We wanted a brand that could represent our technical services, automotive technology, e-commerce and our own software development under one identity. Rather than simply adding another service, we chose to invest in an integrated approach designed around how our customers actually work.',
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
  commitmentText:'The rebrand does not erase our history. It carries forward the experience, technical focus and customer relationships established through ImmoTools Cyprus. RTEQ Solutions is our commitment to building on that foundation — with investment in software, organization and new ways of delivering automotive solutions.',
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
  introduction:'Η RTEQ Automotive Solutions Ltd αποτελεί το επόμενο κεφάλαιο της ImmoTools Cyprus. Συνδυάζουμε την τεχνογνωσία στα ηλεκτρονικά αυτοκινήτων, τις εξειδικευμένες τεχνικές υπηρεσίες, τον επαγγελματικό εξοπλισμό και μια συνεχώς εξελισσόμενη ψηφιακή πλατφόρμα σχεδιασμένη για τους πελάτες μας.',
  aboutTitle:'Με βάση την εμπειρία. Με οδηγό την εξέλιξη.',
  about1:'Η πορεία μας ξεκίνησε με την ImmoTools Cyprus, μέσα από τον προγραμματισμό ηλεκτρονικών συστημάτων αυτοκινήτων, τη διάγνωση, τις επισκευές και την άμεση υποστήριξη επαγγελματιών που βασίζονται καθημερινά σε αυτές τις τεχνολογίες.',
  about2:'Τα σύγχρονα οχήματα απαιτούν ολοένα πιο εξειδικευμένες γνώσεις. Η ομάδα τεχνικών και προγραμματιστών μας συνδυάζει πρακτική εμπειρία με συνεχή ενημέρωση γύρω από τις νέες τεχνολογίες, την ασφάλεια και τις ανάγκες των συνεργείων.',
  newTitle:'Γνωρίστε τη RTEQ Automotive Solutions Ltd',
  newText:'Η ImmoTools Cyprus εξελίσσεται σε RTEQ Solutions. Δεν πρόκειται απλώς για νέα ονομασία ή λογότυπο, αλλά για μια σημαντική επένδυση στον τρόπο με τον οποίο παρέχουμε υπηρεσίες, υποστηρίζουμε τους πελάτες και αναπτύσσουμε τη δική μας τεχνολογία.',
  rebrandLink:'Ανακαλύψτε την πορεία της μετονομασίας μας',
  founderEyebrow:'Ο ΙΔΡΥΤΗΣ ΜΑΣ',founderTitle:'Αντώνης Αρέστη, Ιδρυτής & CEO',
  founderText:'Ο Αντώνης Αρέστη ίδρυσε την ImmoTools Cyprus με επίκεντρο τα ηλεκτρονικά συστήματα αυτοκινήτων, τον προγραμματισμό και την αξιόπιστη τεχνική υποστήριξη. Συνεργαζόμενος στενά με τεχνικούς και επιχειρήσεις του κλάδου, ανέπτυξε την εταιρεία με γνώμονα την επίλυση πραγματικών προβλημάτων, τον επαγγελματισμό και τις μακροχρόνιες σχέσεις εμπιστοσύνης. Σήμερα ηγείται της εξέλιξης της εταιρείας σε RTEQ Automotive Solutions Ltd και της ανάπτυξης του RTEQ OS, ενός ενιαίου ψηφιακού περιβάλλοντος για το μέλλον των υπηρεσιών αυτοκινήτου.',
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
  originTitle:'Από πού ξεκινήσαμε',originText:'Η ImmoTools Cyprus δημιουργήθηκε για να προσφέρει στους επαγγελματίες του αυτοκινήτου εξειδικευμένο προγραμματισμό, διαγνωστικά, λύσεις επισκευής, εργαλεία και τεχνική υποστήριξη. Με την ανάπτυξη των υπηρεσιών αυξήθηκαν και οι διαφορετικές εφαρμογές που χρειάζονταν οι πελάτες για τη συνεργασία μαζί μας.',
  whyTitle:'Γιατί αποφασίσαμε την αλλαγή',whyText:'Η μετάβαση στη RTEQ Solutions εκφράζει ένα ευρύτερο όραμα: μια ταυτότητα που ενώνει τεχνικές υπηρεσίες, τεχνολογία αυτοκινήτου, ηλεκτρονικό εμπόριο και ανάπτυξη λογισμικού. Αντί να προσθέσουμε άλλη μία ανεξάρτητη υπηρεσία, επιλέξαμε να επενδύσουμε σε μια ολοκληρωμένη προσέγγιση, βασισμένη στις πραγματικές ανάγκες των πελατών μας.',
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
  commitmentText:'Η νέα επωνυμία δεν διαγράφει την ιστορία μας. Συνεχίζουμε με την εμπειρία, την τεχνική εξειδίκευση και τις σχέσεις εμπιστοσύνης που αναπτύξαμε ως ImmoTools Cyprus. Η RTEQ Solutions αποτελεί τη δέσμευσή μας να επενδύουμε σε λογισμικό, οργάνωση και νέους τρόπους παροχής λύσεων.',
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
 const{language}=useApp();const copy=story[language==='el'?'el':'en'];
 return <main className="company-story about-story"><PublicSEO/>
  <section className="story-hero">
   <div className="story-hero-content"><span className="story-kicker">{copy.overline}</span><h1>{copy.title}</h1><p className="story-lead">{copy.introduction}</p><div className="story-actions"><Link className="story-button story-button-primary" to="/our-evolution">{copy.rebrandLink}<ArrowRight size={17}/></Link><Link className="story-button story-button-secondary" to="/contact">{copy.contact}</Link></div></div>
   <div className="story-hero-brand"><span className="story-brand-caption">RTEQ AUTOMOTIVE SOLUTIONS LTD</span><img src="/brand/rteq-logo.svg" alt="RTEQ Solutions"/><span className="story-brand-note">AUTOMOTIVE ELECTRONICS · TECHNOLOGY · SERVICES</span></div>
  </section>
  <section className="story-split story-section"><div><span className="story-kicker">{copy.overline}</span><h2>{copy.aboutTitle}</h2></div><div><p>{copy.about1}</p><p>{copy.about2}</p></div></section>
  <section className="story-brand-intro story-section"><div className="story-brand-identity"><img src="/brand/immotools-legacy.svg" alt="ImmoTools Cyprus legacy brand"/><ArrowRight size={29} aria-hidden="true"/><img src="/brand/rteq-logo-light.svg" alt="RTEQ Solutions new brand"/></div><div><span className="story-kicker">RTEQ AUTOMOTIVE SOLUTIONS LTD</span><h2>{copy.newTitle}</h2><p>{copy.newText}</p><Link className="story-text-link" to="/our-evolution">{copy.rebrandLink}<ArrowUpRight size={18}/></Link></div></section>
  <section className="story-founder story-section"><div className="story-founder-monogram" aria-hidden="true"><span>AA</span><small>FOUNDER &amp; CEO</small></div><div><span className="story-kicker">{copy.founderEyebrow}</span><h2>{copy.founderTitle}</h2><p>{copy.founderText}</p><Link className="story-text-link" to="/our-evolution">{copy.founderLink}<ArrowUpRight size={18}/></Link></div></section>
  <section className="story-expertise story-section"><div><span className="story-kicker">RTEQ SOLUTIONS</span><h2>{copy.solutionsTitle}</h2><p>{copy.solutionsText}</p></div><Link className="story-button story-button-secondary" to="/services">{copy.services}<ArrowRight size={17}/></Link></section>
  <section className="story-os-banner story-section"><span className="story-kicker">{copy.osEyebrow}</span><h2>{copy.osTitle}</h2><p>{copy.osText}</p><Link className="story-button story-button-primary" to="/our-evolution">{copy.osLink}<ArrowRight size={17}/></Link></section>
 </main>;
};

export const RebrandPage=()=>{
 const{language}=useApp();const copy=story[language==='el'?'el':'en'];
 return <main className="company-story rebrand-story"><PublicSEO/>
  <section className="story-rebrand-hero story-section"><Link to="/company" className="story-back">← {copy.back}</Link><span className="story-kicker">{copy.transitionEyebrow}</span><h1>{copy.transitionTitle}</h1><p className="story-lead">{copy.transitionLead}</p><div className="story-transition"><div className="story-transition-logo story-old"><img src="/brand/immotools-legacy.svg" alt="ImmoTools Cyprus"/></div><ArrowRight size={36} aria-label="Evolved into"/><div className="story-transition-logo story-new"><img src="/brand/rteq-logo.svg" alt="RTEQ Solutions"/></div></div></section>
  <section className="story-split story-section"><div><span className="story-kicker">01 — IMMO TOOLS CYPRUS</span><h2>{copy.originTitle}</h2></div><p>{copy.originText}</p></section>
  <section className="story-split story-section story-light"><div><span className="story-kicker">02 — RTEQ SOLUTIONS</span><h2>{copy.whyTitle}</h2></div><p>{copy.whyText}</p></section>
  <section className="story-section story-compare"><div className="story-compare-card story-before"><span className="story-kicker">{copy.beforeLabel}</span><h2>{copy.beforeTitle}</h2><p>{copy.beforeText}</p></div><div className="story-compare-card story-after"><span className="story-kicker">{copy.afterLabel}</span><h2>{copy.afterTitle}</h2><p>{copy.afterText}</p></div></section>
  <section className="story-os-features story-section"><div className="story-section-heading"><span className="story-kicker">RTEQ OS</span><h2>{copy.osSectionTitle}</h2><p>{copy.osSectionLead}</p></div><div className="story-feature-grid">{copy.features.map(([heading,desc],index)=>{const Icon=productIcons[index];return <article className="story-feature" key={heading}><div className="story-feature-icon"><Icon size={23}/></div><h3>{heading}</h3><p>{desc}</p></article>;})}</div></section>
  <section className="story-benefits story-section"><div><span className="story-kicker">CUSTOMER EXPERIENCE</span><h2>{copy.benefitsTitle}</h2><ul>{copy.benefits.map(value=><li key={value}><CheckCircle2 size={19}/><span>{value}</span></li>)}</ul></div><div className="story-pathway"><div><span>01</span>{copy.pathway1}</div><div><span>02</span>{copy.pathway2}</div><div><span>03</span>{copy.pathway3}</div></div></section>
  <section className="story-last-section story-section"><div><span className="story-kicker">IMMO TOOLS → RTEQ SOLUTIONS</span><h2>{copy.commitmentTitle}</h2><p>{copy.commitmentText}</p></div><div className="story-actions"><Link className="story-button story-button-primary" to="/login">{copy.signIn}<ArrowRight size={17}/></Link><Link className="story-button story-button-secondary" to="/services">{copy.services}</Link></div></section>
 </main>;
};
