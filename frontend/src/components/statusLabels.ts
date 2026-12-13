export function labels(el:boolean){
 const L=(a:string,b:string)=>el?b:a;
 const services:Record<string,string>={
  platform:L('Account access','Πρόσβαση λογαριασμού'),shop:L('Shop catalogue','Κατάλογος καταστήματος'),
  orders:L('Shop orders','Παραγγελίες'),devices:L('Tools and products','Εργαλεία και προϊόντα'),
  licences:L('Licences','Άδειες'),wallet:L('Wallet','Πορτοφόλι'),files:L('File service','Υπηρεσία αρχείων'),
  support:L('Support tickets','Αιτήματα υποστήριξης'),remote:L('Remote sessions','Απομακρυσμένες συνεδρίες'),
  messages:L('Messages','Μηνύματα'),assistant:L('AI assistant','Βοηθός AI'),payments:L('Payment processing','Επεξεργασία πληρωμών'),
  scanner:L('Upload scanning','Σάρωση μεταφορτώσεων'),storage:L('File storage','Αποθήκευση αρχείων'),
  sales:L('Sales orders','Πωλήσεις'),customers:L('Customer records','Πελάτες'),events:L('Events','Εκδηλώσεις'),
  vat:L('VAT verification','Έλεγχος ΑΦΜ'),seo:L('Website indexing','Ευρετηρίαση ιστοτόπου'),
  email:L('Email delivery','Αποστολή email'),reports:L('Report exports','Εξαγωγές αναφορών'),
  inventory:L('Inventory','Απόθεμα'),pos:L('Point of sale catalogue','Κατάλογος ταμείου'),
  backups:L('Database backups','Αντίγραφα ασφαλείας'),authentication:L('Sign-in monitoring','Έλεγχος συνδέσεων'),
  database:L('Database','Βάση δεδομένων')
 };
 const reasons:Record<string,string>={
  ok:L('The data source responded to the read check.','Η πηγή δεδομένων απάντησε στον έλεγχο ανάγνωσης.'),
  ready:L('The readiness check passed.','Ο έλεγχος ετοιμότητας ολοκληρώθηκε.'),
  configured:L('Email is configured. No message was sent during this check.','Το email έχει ρυθμιστεί. Δεν στάλθηκε μήνυμα κατά τον έλεγχο.'),
  slow:L('The check took at least one second. Allow extra time for requests.','Ο έλεγχος διήρκεσε τουλάχιστον ένα δευτερόλεπτο. Περιμένετε λίγο περισσότερο.'),
  offline:L('The service did not respond successfully. Try again after recovery.','Η υπηρεσία δεν απάντησε με επιτυχία. Δοκιμάστε μετά την αποκατάσταση.'),
  timeout:L('The check timed out. Check existing requests before trying again.','Έληξε το χρονικό όριο. Ελέγξτε τα αιτήματά σας πριν δοκιμάσετε ξανά.'),
  queue:L('Processing is delayed. Wait for confirmation before submitting again.','Η επεξεργασία καθυστερεί. Περιμένετε επιβεβαίωση πριν από νέα υποβολή.'),
  review:L('Some work needs staff review. Processing may take longer.','Απαιτείται έλεγχος από το προσωπικό. Ενδέχεται να υπάρξουν καθυστερήσεις.'),
  errors:L('Recent server errors may interrupt requests. Check whether your last change was saved.','Πρόσφατα σφάλματα ενδέχεται να διακόψουν αιτήματα. Ελέγξτε αν αποθηκεύτηκαν οι αλλαγές.'),
  handoff:L('Automatic replies are paused. You can still request a live agent.','Οι αυτόματες απαντήσεις έχουν διακοπεί. Μπορείτε να ζητήσετε εκπρόσωπο.'),
  chat_disabled:L('Chat is temporarily disabled. Use another contact method.','Η συνομιλία έχει απενεργοποιηθεί προσωρινά. Χρησιμοποιήστε άλλο τρόπο επικοινωνίας.'),
  disabled:L('The storefront is currently disabled.','Το κατάστημα είναι απενεργοποιημένο.'),
  noindex:L('Search indexing is disabled. Review this setting before publishing.','Η ευρετηρίαση είναι απενεργοποιημένη. Ελέγξτε τη ρύθμιση πριν από τη δημοσίευση.'),
  not_configured:L('Configuration is missing. Ask an administrator to review the integration.','Λείπουν ρυθμίσεις. Ζητήστε από διαχειριστή να ελέγξει τη σύνδεση.'),
  stale:L('The last successful backup is over 26 hours old. Check the schedule.','Πέρασαν πάνω από 26 ώρες από το τελευταίο αντίγραφο. Ελέγξτε το πρόγραμμα.'),
  failed:L('The last backup failed. Inspect the job and verify a recovery copy.','Το αντίγραφο απέτυχε. Ελέγξτε την εργασία και δοκιμάστε επαναφορά.'),
  stalled:L('Backup has run for over three hours. Review progress.','Η εργασία αντιγράφου διαρκεί πάνω από τρεις ώρες. Ελέγξτε την πρόοδο.'),
  invalid:L('The backup status report could not be validated.','Η αναφορά αντιγράφων δεν επαληθεύτηκε.'),
  missing:L('The backup report is missing. Verify the scheduled job.','Λείπει η αναφορά αντιγράφων. Ελέγξτε την προγραμματισμένη εργασία.'),
  running:L('A backup is currently running.','Δημιουργείται αντίγραφο ασφαλείας.'),
  partial:L('Some national VAT registers are unavailable. Retry the affected country later.','Ορισμένα εθνικά μητρώα ΦΠΑ δεν είναι διαθέσιμα. Δοκιμάστε αργότερα.'),
  unknown:L('The service returned an unrecognised result.','Μη αναγνωρίσιμο αποτέλεσμα ελέγχου.'),
  not_checked:L('No recent result is available. Refresh to check again.','Δεν υπάρχει πρόσφατη μέτρηση. Ανανεώστε τη σελίδα.')
 };
 const healthy:Record<string,string>={
  database:L('The database answered a connection check.','Η βάση απάντησε στον έλεγχο σύνδεσης.'),
  authentication:L('Recent sign-in failures are below the alert threshold.','Οι αποτυχημένες συνδέσεις είναι κάτω από το όριο ειδοποίησης.'),
  backups:L('The latest scheduled backup report shows success.','Η τελευταία αναφορά αντιγράφου δείχνει επιτυχία.'),
  seo:L('The site allows search engines to index public pages.','Επιτρέπεται η ευρετηρίαση των δημόσιων σελίδων.'),
  vat:L('The European VIES status service is available. Checked every five minutes.','Η υπηρεσία κατάστασης VIES είναι διαθέσιμη. Έλεγχος ανά πέντε λεπτά.'),
  payments:L('Payment records are readable. The check does not charge a card.','Τα στοιχεία πληρωμών είναι προσβάσιμα. Δεν γίνεται χρέωση κάρτας.'),
  scanner:L('The file scanner responded and can accept uploads.','Ο σαρωτής απάντησε και δέχεται αρχεία.')
 };
 const explain=(key:string,reason:string)=>{
  if(key==='backups'&&reason==='not_configured')return L('Automatic backup reporting is not configured. Verify the schedule and last restore test.','Δεν έχει ρυθμιστεί αναφορά αντιγράφων. Ελέγξτε το πρόγραμμα και τη δοκιμή επαναφοράς.');
  if(key==='authentication'&&reason==='review')return L('Sign-in failures increased. Review authentication alerts.','Αυξήθηκαν οι αποτυχημένες συνδέσεις. Ελέγξτε τις ειδοποιήσεις.');
  if(key==='scanner'&&reason==='offline')return L('New uploads cannot be cleared for use. Wait before uploading again.','Νέα αρχεία δεν μπορούν να ελεγχθούν. Περιμένετε πριν τα ανεβάσετε ξανά.');
  if(key==='payments'&&reason==='review')return L('Some payment confirmations need review. Check your order before paying again.','Ορισμένες πληρωμές χρειάζονται έλεγχο. Ελέγξτε την παραγγελία πριν πληρώσετε ξανά.');
  if(['ok','ready'].includes(reason)&&healthy[key])return healthy[key];
  return reasons[reason]||reasons.unknown;
 };
 return {L,services,explain};
}
