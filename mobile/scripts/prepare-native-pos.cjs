// Prepare an isolated native POS build in a disposable copy of mobile/.
// The ordinary portal package manifest and committed lockfile stay unchanged.
const fs=require('node:fs');
const path=require('node:path');
const root=path.resolve(__dirname,'..');
const configFile=path.join(root,'app.json');
const config=JSON.parse(fs.readFileSync(configFile,'utf8'));
if(config.expo.android.package!=='com.rteqsolutions.portal')throw Error('Use a clean mobile checkout');
config.expo.name='RTEQ POS';
config.expo.slug='rteq-pos';
config.expo.scheme='rteq-pos';
config.expo.android.package='com.rteqsolutions.pos';
config.expo.ios.bundleIdentifier='com.rteqsolutions.pos';
config.expo.ios.supportsTablet=false;
// Stripe Terminal 6 requires Android API 26; do not lower or override the library manifest.
config.expo.plugins.push(['expo-build-properties',{android:{minSdkVersion:26}}]);
config.expo.plugins.push(['@stripe/stripe-terminal-react-native',{
  appDelegate:true,tapToPayCheck:true,
  locationWhenInUsePermission:'Location is required for in-person payments.',
  bluetoothAlwaysUsagePermission:'Bluetooth is required for compatible payment readers.'
}]);
if(process.env.RTEQ_POS_IOS_ENTITLEMENT_APPROVED==='1'){
  config.expo.ios.entitlements={...config.expo.ios.entitlements,'com.apple.developer.proximity-reader.payment.acceptance':true};
}
fs.writeFileSync(configFile,JSON.stringify(config,null,2)+'\n');
fs.copyFileSync(path.join(root,'native-pos','NativeTapToPay.tsx.template'),path.join(root,'src','pos','NativeTapToPay.tsx'));
fs.writeFileSync(path.join(root,'src','app','index.tsx'),"import { Redirect } from 'expo-router';\nexport default function PosEntry(){return <Redirect href=\"/staff-pos\"/>;}\n");
console.log('Native POS variant prepared. Install pinned SDK; do not activate live collection without device acceptance.');
