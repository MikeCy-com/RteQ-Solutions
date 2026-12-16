export const BUSINESS_HINTS:Record<string,{en:string;el:string}>={
 wallet_available:{en:'Available balance of service credits in your wallet, excluding credits currently reserved.',el:'Διαθέσιμο υπόλοιπο πιστωτικών μονάδων υπηρεσιών στο πορτοφόλι, χωρίς τις δεσμευμένες μονάδες.'},
 open_tickets:{en:'Support tickets counted within your authorized workspace or customer account.',el:'Αιτήματα υποστήριξης που υπολογίζονται στο εξουσιοδοτημένο περιβάλλον ή στον λογαριασμό πελάτη σας.'},
 registered_tools:{en:'Tool and licence entitlements associated with your customer account.',el:'Δικαιώματα εργαλείων και αδειών που συνδέονται με τον λογαριασμό πελάτη σας.'},
 file_queue:{en:'File service orders in the dashboard scope. Open File Services to view their individual status.',el:'Παραγγελίες υπηρεσιών αρχείων στο εύρος του πίνακα. Ανοίξτε τις Υπηρεσίες Αρχείων για την κατάσταση κάθε παραγγελίας.'},
 active_customers:{en:'Customers counted by this workspace dashboard, within your permitted customer scope.',el:'Πελάτες που υπολογίζονται στον πίνακα εργασίας, στο επιτρεπόμενο εύρος πελατών.'},
 unread_messages:{en:'Unread message count for this workspace. Open Messages to review conversations.',el:'Αριθμός μη αναγνωσμένων μηνυμάτων στον χώρο εργασίας. Ανοίξτε τα Μηνύματα για τις συνομιλίες.'},
 facebook_comments:{en:'Total top-level comments reported by Facebook for this post, subject to provider permissions and visibility. The list shows at most 25 text comments; replies are not included.',el:'Σύνολο σχολίων πρώτου επιπέδου που αναφέρει το Facebook, με βάση τα δικαιώματα και την ορατότητα. Η λίστα δείχνει έως 25 σχόλια κειμένου, χωρίς απαντήσεις.'},
 facebook_reactions:{en:'Aggregate reactions reported by Facebook for this post. A dash means the provider did not return a verified count; it does not mean zero.',el:'Συνολικές αντιδράσεις που αναφέρει το Facebook για την ανάρτηση. Η παύλα σημαίνει ότι ο πάροχος δεν επέστρεψε επιβεβαιωμένο αριθμό, όχι μηδέν.'},
 wallet_reserved:{"en":"Service credits reserved for file orders and other eligible work. They are not available for a new order while the reservation is active.","el":"Πιστωτικές μονάδες δεσμευμένες για παραγγελίες αρχείων και άλλες επιλέξιμες εργασίες. Δεν διατίθενται για νέα παραγγελία όσο ισχύει η δέσμευση."},
 wallet_pending:{"en":"Sum of token funding requests currently marked pending. This is not an available balance or a confirmed payment.","el":"Άθροισμα αιτημάτων φόρτισης μονάδων σε εκκρεμότητα. Δεν αποτελεί διαθέσιμο υπόλοιπο ή επιβεβαιωμένη πληρωμή."},
 service_status:{"en":"The latest observed service checks, not a guarantee of future availability or successful transactions. Stale or missing checks mean the current state is unknown.","el":"Οι τελευταίοι καταγεγραμμένοι έλεγχοι υπηρεσιών, όχι εγγύηση μελλοντικής διαθεσιμότητας ή επιτυχίας συναλλαγών. Παλιές ή ελλιπείς μετρήσεις σημαίνουν άγνωστη τρέχουσα κατάσταση."},
 status_history:{"en":"Recorded service checks for the selected UTC day. Monitoring gaps are not counted as successful checks and are not proof of an outage.","el":"Καταγεγραμμένοι έλεγχοι για την επιλεγμένη ημέρα UTC. Τα κενά καταγραφής δεν θεωρούνται επιτυχημένοι έλεγχοι ούτε αποδεικνύουν διακοπή."},
 active_sessions:{"en":"Sessions associated with your account. Revoking another session removes its access; it does not delete your account.","el":"Συνεδρίες που συνδέονται με τον λογαριασμό σας. Η ανάκληση άλλης συνεδρίας αφαιρεί την πρόσβασή της χωρίς διαγραφή του λογαριασμού."},
 operational_alerts:{"en":"Operational checks flag conditions requiring attention. Acknowledging an alert records the response; it does not prove that the underlying issue is resolved.","el":"Οι λειτουργικοί έλεγχοι επισημαίνουν συνθήκες που απαιτούν προσοχή. Η αναγνώριση καταγράφει την ανταπόκριση, αλλά δεν αποδεικνύει επίλυση του προβλήματος."},
 overdue_invoices:{"en":"Issued, partially paid or overdue invoices within your authorized customer scope whose due date is before today.","el":"Εκδοθέντα, μερικώς εξοφλημένα ή ληξιπρόθεσμα τιμολόγια στο επιτρεπόμενο εύρος πελατών, με ημερομηνία λήξης πριν από σήμερα."},
 failed_payments:{"en":"Online checkout orders in your authorized customer scope with a failed payment status. This is a count of orders, not a monetary loss.","el":"Ηλεκτρονικές παραγγελίες στο επιτρεπόμενο εύρος πελατών με αποτυχημένη πληρωμή. Πρόκειται για αριθμό παραγγελιών, όχι ποσό ζημίας."},
 payments_to_verify:{"en":"Payment records awaiting verification within your authorized customer scope.","el":"Εγγραφές πληρωμών που αναμένουν επαλήθευση στο επιτρεπόμενο εύρος πελατών."},
 credit_notes_to_review:{"en":"Credit notes awaiting approval within your authorized customer scope.","el":"Πιστωτικά σημειώματα που αναμένουν έγκριση στο επιτρεπόμενο εύρος πελατών."},
 funding_to_review:{"en":"Funding requests marked pending or awaiting policy review within your authorized customer scope.","el":"Αιτήματα φόρτισης σε εκκρεμότητα ή σε αναμονή ελέγχου πολιτικής στο επιτρεπόμενο εύρος πελατών."},
 expense_drafts:{"en":"Company expense records still marked draft. A draft does not represent a posted accounting entry.","el":"Εταιρικές εγγραφές εξόδων που παραμένουν προσχέδια. Το προσχέδιο δεν αποτελεί καταχωρισμένη λογιστική εγγραφή."},
 expense_drafts_to_review:{"en":"Company expense records awaiting approval, not yet approved or posted.","el":"Εταιρικές εγγραφές εξόδων σε αναμονή έγκρισης, χωρίς ολοκληρωμένη έγκριση ή λογιστική καταχώριση."},
 sales_product_gross:{"en":"Original pre-tax merchandise value from immutable checkout lines on provider-verified online Shop orders in the selected UTC payment month. Product-level refund allocation is unavailable; POS and direct Sales orders are excluded.","el":"Αρχική αξία εμπορευμάτων προ φόρου από αμετάβλητες γραμμές checkout, σε επαληθευμένες ηλεκτρονικές παραγγελίες του επιλεγμένου μήνα πληρωμής UTC. Δεν υπάρχει κατανομή επιστροφών ανά προϊόν· εξαιρούνται POS και άμεσες πωλήσεις."},
 sales_partner_gross:{"en":"Original merchandise subtotals before tax, shipping and refunds on provider-verified dealer/reseller online Shop orders in the selected UTC payment month.","el":"Αρχικά υποσύνολα εμπορευμάτων πριν από φόρους, μεταφορικά και επιστροφές, σε επαληθευμένες ηλεκτρονικές παραγγελίες μεταπωλητών του επιλεγμένου μήνα πληρωμής UTC."},
 sales_partner_net:{"en":"Verified dealer/reseller online Shop collections in the selected UTC payment month, including tax and shipping, less provider-confirmed refunds. This is not a dealer payout, commission or revenue-share figure.","el":"Επαληθευμένες εισπράξεις ηλεκτρονικών παραγγελιών μεταπωλητών στον επιλεγμένο μήνα πληρωμής UTC, με φόρους και μεταφορικά, μείον επιβεβαιωμένες επιστροφές. Δεν αποτελούν πληρωμή ή προμήθεια αντιπροσώπου ούτε κατανομή εσόδων."},
 sales_average_merchandise:{"en":"Average original merchandise subtotal per verified online Shop order in the selected report scope and currency, before tax, shipping and refunds. This is not average net cash collected.","el":"Μέσο αρχικό υποσύνολο εμπορευμάτων ανά επαληθευμένη ηλεκτρονική παραγγελία στο επιλεγμένο εύρος και νόμισμα της αναφοράς, πριν από φόρους, μεταφορικά και επιστροφές. Δεν είναι μέση καθαρή είσπραξη."},
 gross_merchandise:{
  en:'Sum of immutable merchandise subtotals on verified-paid/refunded orders created in the selected period.',
  el:'Το άθροισμα των αμετάβλητων υποσυνόλων αξίας εμπορευμάτων από παραγγελίες με επαληθευμένη πληρωμή ή επιστροφή, που δημιουργήθηκαν στην επιλεγμένη περίοδο.',
 },
 net_collected:{
  en:'Verified collected total including tax and shipping, less provider-confirmed refunds. Not a tax-exclusive net-sales figure.',
  el:'Το επαληθευμένο συνολικό ποσό εισπράξεων, μαζί με φόρους και μεταφορικά, μείον τις επιστροφές που επιβεβαίωσε ο πάροχος. Δεν είναι καθαρές πωλήσεις χωρίς φόρο.',
 },
 dealer_revenue:{
  en:'Net collected on verified-paid/refunded dealer-channel orders. Includes tax and shipping and is not a dealer payout, commission, or revenue-share calculation.',
  el:'Οι καθαρές εισπράξεις από παραγγελίες καναλιού αντιπροσώπων με επαληθευμένη πληρωμή ή επιστροφή. Περιλαμβάνουν φόρους και μεταφορικά και δεν αποτελούν πληρωμή, προμήθεια ή υπολογισμό κατανομής εσόδων αντιπροσώπου.',
 },
 best_sellers:{
  en:'Top items by units on provider-verified paid online-shop orders in the selected period. Fully or partially refunded orders are excluded; product quantities and merchandise value use immutable checkout line snapshots and are not adjusted by product-level returns. Currency amounts are shown separately.',
  el:'Τα κορυφαία προϊόντα βάσει τεμαχίων σε ηλεκτρονικές παραγγελίες που έχουν επαληθευτεί ως πληρωμένες από τον πάροχο στην επιλεγμένη περίοδο. Οι πλήρως ή μερικώς επιστραφείσες παραγγελίες εξαιρούνται. Οι ποσότητες και η αξία προϊόντων βασίζονται στα αμετάβλητα στιγμιότυπα γραμμών checkout και δεν προσαρμόζονται για επιστροφές ανά προϊόν. Τα ποσά εμφανίζονται χωριστά ανά νόμισμα.',
 },
 taxonomy_sales:{
  en:'Sales by brand or product category on provider-verified paid online-shop orders. Brand and category IDs come from the checkout line snapshot. Older lines without taxonomy IDs appear as unassigned. Current directory labels are displayed. Products assigned to multiple categories count once in each category, so category totals are not additive. Fully or partially refunded orders are excluded. Currency amounts are shown separately.',
  el:'Πωλήσεις ανά μάρκα ή κατηγορία προϊόντος σε ηλεκτρονικές παραγγελίες που έχουν επαληθευτεί ως πληρωμένες από τον πάροχο. Οι κωδικοί μάρκας και κατηγορίας προέρχονται από το στιγμιότυπο της γραμμής checkout. Παλαιότερες γραμμές χωρίς κωδικούς ταξινόμησης εμφανίζονται ως μη αντιστοιχισμένες. Εμφανίζονται οι τρέχουσες ονομασίες του καταλόγου. Τα προϊόντα που ανήκουν σε πολλές κατηγορίες υπολογίζονται μία φορά σε κάθε κατηγορία, επομένως τα σύνολα κατηγοριών δεν αθροίζονται. Οι πλήρως ή μερικώς επιστραφείσες παραγγελίες εξαιρούνται. Τα ποσά εμφανίζονται χωριστά ανά νόμισμα.',
 },
 currency:{
  en:'Currencies are never added together.',
  el:'Τα ποσά σε διαφορετικά νομίσματα δεν αθροίζονται μεταξύ τους.',
 },
 provider_collections:{
  en:'Verified online Shop collections by Stripe or Revolut; excludes invoice links and POS sales. Amounts are order totals less confirmed refunds, not payouts or merchant settlement.',
  el:'Επαληθευμένες εισπράξεις ηλεκτρονικού καταστήματος μέσω Stripe ή Revolut. Εξαιρούνται σύνδεσμοι πληρωμής τιμολογίων και πωλήσεις POS. Τα ποσά είναι σύνολα παραγγελιών μείον επιβεβαιωμένες επιστροφές και δεν αποτελούν εκκαθαρίσεις ή πληρωμές εμπόρου.',
 },
};
export function businessHint(key:string,language='en',fallback=''){
 const row=BUSINESS_HINTS[key];
 return row?.[language==='el'?'el':'en']||fallback||'';
}
