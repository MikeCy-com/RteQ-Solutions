import { useState } from 'react';
import { Text, StyleSheet, View } from 'react-native';
import { router } from 'expo-router';
import NativeTapToPay from '../pos/NativeTapToPay';
import { posStaffLogin, posStaffMfa, posStaffSales, posStaffVerifySale, posStaffLogout, MobileApiError, type PosStaffSession, type PosPendingSale } from '../auth/api';
import { AppScreen, BrandHeader, Card, colors, typography, FormField, PrimaryButton, QuietButton, ErrorMessage } from '../ui/brand';

export default function StaffPosScreen() {
  const [locale,setLocale]=useState<'en'|'el'>('en');
  const [email,setEmail]=useState(''),[password,setPassword]=useState(''),[challenge,setChallenge]=useState(''),[code,setCode]=useState('');
  // Do not persist a staff credential or reuse the customer portal's session.
  const [session,setSession]=useState<PosStaffSession|null>(null),[sales,setSales]=useState<PosPendingSale[]>([]);
  const [busy,setBusy]=useState(false),[error,setError]=useState(''),[notice,setNotice]=useState(''),[selectedSale,setSelectedSale]=useState<string|null>(null);
  const el=locale==='el',t=(en:string,gr:string)=>el?gr:en;
  const clear=()=>{setSelectedSale(null);setSession(null);setSales([]);setChallenge('');setCode('');setPassword('');};
  const action=async(work:()=>Promise<void>)=>{if(busy)return;setBusy(true);setError('');setNotice('');try{await work();}catch(e){if(e instanceof MobileApiError&&e.status===401){clear();}setError(e instanceof Error?e.message:t('Please try again.','Προσπαθήστε ξανά.'));}finally{setBusy(false);}};
  const login=()=>action(async()=>{const result=await posStaffLogin(email,password);setPassword('');setChallenge(result.challenge);});
  const mfa=()=>action(async()=>{const result=await posStaffMfa(challenge,code);setChallenge('');setCode('');setSession(result);setSales(await posStaffSales(result.access_token));});
  const refresh=()=>action(async()=>{if(session){const rows=await posStaffSales(session.access_token);setSales(rows);if(!rows.some(row=>row.id===selectedSale))setSelectedSale(null);}});
  const verify=(sale:PosPendingSale)=>action(async()=>{if(!session)return;const result=await posStaffVerifySale(session.access_token,sale.id);setNotice(result.payment_status==='paid'?t('Payment verified. Return to the register for the receipt.','Η πληρωμή επαληθεύτηκε. Επιστρέψτε στο ταμείο για την απόδειξη.'):t('Payment remains pending.','Η πληρωμή εκκρεμεί.'));setSales(await posStaffSales(session.access_token));});
  const logout=()=>action(async()=>{try{if(session)await posStaffLogout(session.access_token);}finally{clear();}});
  return <AppScreen><BrandHeader eyebrow={t('STAFF POS','ΤΑΜΕΙΟ ΠΡΟΣΩΠΙΚΟΥ')} locale={el?'EN':'EL'} onToggleLocale={()=>setLocale(el?'en':'el')}/>
    <Text style={styles.title}>{session?t('Stripe POS sales','Πωλήσεις Stripe POS'):t('Staff sign-in','Σύνδεση προσωπικού')}</Text>
    <Text style={styles.note}>{t('Dedicated cashier access. Authenticator verification is required. Native Tap to Pay requires the approved POS build and device certification.','Πρόσβαση μόνο για ταμίες με επαλήθευση εφαρμογής. Η είσπραξη Tap to Pay απαιτεί εγκεκριμένη εγγενή έκδοση και πιστοποίηση συσκευής.')}</Text>
    {!session?<Card>{challenge?<><FormField label={t('Authenticator code','Κωδικός επαλήθευσης')} keyboardType="number-pad" maxLength={6} value={code} onChangeText={setCode} autoComplete="one-time-code"/><PrimaryButton label={t('Verify','Επαλήθευση')} busy={busy} disabled={!/^\d{6}$/.test(code)} onPress={()=>void mfa()}/><QuietButton label={t('Start again','Νέα σύνδεση')} onPress={()=>{if(!busy)clear();}}/></>:<><FormField label="Email" value={email} onChangeText={setEmail} autoCapitalize="none" keyboardType="email-address" autoComplete="email"/><FormField label={t('Password','Κωδικός πρόσβασης')} value={password} onChangeText={setPassword} secureTextEntry autoComplete="current-password"/><PrimaryButton busy={busy} disabled={!email.trim()||!password} label={t('Sign in','Σύνδεση')} onPress={()=>void login()}/></>}</Card>:<><Card><Text style={styles.name}>{session.user.name}</Text><PrimaryButton busy={busy} label={t('Refresh my pending sales','Ανανέωση εκκρεμών πωλήσεων')} onPress={()=>void refresh()}/></Card>{sales.length===0&&<Text style={styles.note}>{t('No pending Stripe sales.','Δεν υπάρχουν εκκρεμείς πωλήσεις Stripe.')}</Text>}{sales.map(sale=><Card key={sale.id} style={styles.sale}><Text style={styles.name}>{(sale.amount_total_minor/100).toFixed(2)} {sale.currency}</Text><Text style={styles.note}>{sale.provider_phase}</Text>{sale.provider_phase==='awaiting_capture'&&<>{selectedSale===sale.id?<NativeTapToPay token={session.access_token} sale={sale} language={locale} onVerified={async result=>{setNotice(result.payment_status==='paid'?t('Payment verified. Return to the register for the receipt.','Η πληρωμή επαληθεύτηκε. Επιστρέψτε στο ταμείο για την απόδειξη.'):t('Payment remains pending.','Η πληρωμή εκκρεμεί.'));setSales(await posStaffSales(session.access_token));}}/>:<PrimaryButton busy={busy} disabled={selectedSale!==null} label={t('Select payment','Επιλογή πληρωμής')} onPress={()=>setSelectedSale(sale.id)}/>}</>}<PrimaryButton busy={busy} label={t('Verify existing payment','Επαλήθευση υπάρχουσας πληρωμής')} onPress={()=>void verify(sale)}/></Card>)}<QuietButton label={t('Sign out','Αποσύνδεση')} onPress={()=>void logout()}/></>}
    {error?<ErrorMessage>{error}</ErrorMessage>:null}{notice?<Text style={styles.note}>{notice}</Text>:null}
    <View style={styles.sale}><QuietButton label={t('Return to customer portal','Επιστροφή στην πύλη πελατών')} onPress={()=>{if(!session&&!busy){clear();router.replace('/sign-in');}}}/></View>
  </AppScreen>;
}
const styles=StyleSheet.create({title:{color:colors.paper,...typography.pageTitle},note:{color:colors.muted,lineHeight:21,marginVertical:14},name:{color:colors.paper,fontSize:20,fontWeight:'700'},sale:{marginTop:16}});
