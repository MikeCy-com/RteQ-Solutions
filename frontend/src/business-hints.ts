export const BUSINESS_HINTS:Record<string,{en:string;el:string}>={
 wallet_available:{en:'Available balance of service credits in your wallet, excluding credits currently reserved.',el:'Διαθέσιμο υπόλοιπο πιστωτικών μονάδων υπηρεσιών στο πορτοφόλι, χωρίς τις δεσμευμένες μονάδες.'},
 open_tickets:{en:'Support tickets counted within your authorized workspace or customer account.',el:'Αιτήματα υποστήριξης που υπολογίζονται στο εξουσιοδοτημένο περιβάλλον ή στον λογαριασμό πελάτη σας.'},
 registered_tools:{en:'Tool and licence entitlements associated with your customer account.',el:'Δικαιώματα εργαλείων και αδειών που συνδέονται με τον λογαριασμό πελάτη σας.'},
 file_queue:{en:'File service orders in the dashboard scope. Open File Services to view their individual status.',el:'Παραγγελίες υπηρεσιών αρχείων στο εύρος του πίνακα. Ανοίξτε τις Υπηρεσίες Αρχείων για την κατάσταση κάθε παραγγελίας.'},
 active_customers:{en:'Customers counted by this workspace dashboard, within your permitted customer scope.',el:'Πελάτες που υπολογίζονται στον πίνακα εργασίας, στο επιτρεπόμενο εύρος πελατών.'},
 unread_messages:{en:'Unread message count for this workspace. Open Messages to review conversations.',el:'Αριθμός μη αναγνωσμένων μηνυμάτων στον χώρο εργασίας. Ανοίξτε τα Μηνύματα για τις συνομιλίες.'},
 facebook_comments:{en:'Total top-level comments reported by Facebook for this post, subject to provider permissions and visibility. The list shows at most 25 text comments; replies are not included.',el:'Σύνολο σχολίων πρώτου επιπέδου που αναφέρει το Facebook, με βάση τα δικαιώματα και την ορατότητα. Η λίστα δείχνει έως 25 σχόλια κειμένου, χωρίς απαντήσεις.'},
 facebook_reactions:{en:'Aggregate reactions reported by Facebook for this post. A dash means the provider did not return a verified count; it does not mean zero.',el:'Συνολικές αντιδράσεις που αναφέρει το Facebook για την ανάρτηση. Η παύλα σημαίνει ότι ο πάροχος δεν επέστρεψε επιβεβαιωμένο αριθμό, όχι μηδέν.'},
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
