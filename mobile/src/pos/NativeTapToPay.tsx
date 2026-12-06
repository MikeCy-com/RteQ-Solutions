import { Text } from 'react-native';
import type { PosPendingSale } from '../auth/api';
import { colors } from '../ui/brand';

export type NativeTapToPayProps = {
  token: string;
  sale: PosPendingSale;
  language: 'en' | 'el';
  onVerified: (sale: PosPendingSale) => Promise<void>;
};
export default function NativeTapToPay({language}:NativeTapToPayProps) {
  return <Text style={{color:colors.muted}}>{language==='el'?'Απαιτείται η εγκεκριμένη εγγενής έκδοση POS για Tap to Pay.':'Tap to Pay requires the approved native POS build.'}</Text>;
}
