import { useEffect, useState } from 'react';
import { Link } from 'expo-router';
import { Pressable, StyleSheet, Text, View } from 'react-native';

import {
  createMobileVehicle,
  listMobileVehicleAccounts,
  listMobileVehicles,
  updateMobileVehicle,
  type MobileVehicle,
  type MobileVehicleAccount,
  type MobileVehicleInput,
} from '../../auth/api';
import { useAuth } from '../../auth/AuthProvider';
import { text, type Locale } from '../../i18n/strings';
import { AppScreen, BrandHeader, Card, colors, ErrorMessage, FormField, PrimaryButton, QuietButton } from '../../ui/brand';

type VehicleDraft = {
  make: string;
  model: string;
  year: string;
  engine: string;
  transmission: string;
  fuel_type: string;
  ecu_identifier: string;
  tcu_identifier: string;
  vin: string;
  license_plate: string;
  registration_country: string;
  mileage_km: string;
  modifications: string;
  technical_details: string;
};

type VehicleUnitDraft = {
  unit_type: 'ecu' | 'tcu' | 'other';
  manufacturer: string;
  model: string;
  hardware_ids: string;
  software_ids: string;
  calibration_ids: string;
};

const emptyUnit = (): VehicleUnitDraft => ({ unit_type: 'ecu', manufacturer: '', model: '', hardware_ids: '', software_ids: '', calibration_ids: '' });

const emptyDraft = (): VehicleDraft => ({
  make: '', model: '', year: '', engine: '', transmission: '', fuel_type: '',
  ecu_identifier: '', tcu_identifier: '', vin: '', license_plate: '',
  registration_country: '', mileage_km: '', modifications: '', technical_details: '',
});

function draftFrom(vehicle: MobileVehicle): VehicleDraft {
  return {
    make: vehicle.make ?? '', model: vehicle.model ?? '', year: vehicle.year == null ? '' : String(vehicle.year),
    engine: vehicle.engine ?? '', transmission: vehicle.transmission ?? '', fuel_type: vehicle.fuel_type ?? '',
    ecu_identifier: vehicle.ecu_identifier ?? '', tcu_identifier: vehicle.tcu_identifier ?? '', vin: '', license_plate: '',
    registration_country: vehicle.registration_country ?? '', mileage_km: vehicle.mileage_km == null ? '' : String(vehicle.mileage_km),
    modifications: vehicle.modifications ?? '', technical_details: vehicle.technical_details ?? '',
  };
}

function controlUnitLabel(vehicle: MobileVehicle) {
  return (vehicle.technical_control_units ?? []).map(unit => {
    const identity = [unit.unit_type?.toUpperCase(), unit.manufacturer, unit.model].filter(Boolean).join(' ');
    const ids = [...(unit.hardware_ids ?? []), ...(unit.software_ids ?? []), ...(unit.calibration_ids ?? [])];
    return [identity, ids.length ? ids.join(', ') : ''].filter(Boolean).join(' · ');
  }).filter(Boolean).join('\n');
}

function unitDraftsFrom(vehicle: MobileVehicle): VehicleUnitDraft[] {
  return (vehicle.technical_control_units ?? []).map(unit => ({
    unit_type: unit.unit_type ?? 'ecu', manufacturer: unit.manufacturer ?? '', model: unit.model ?? '',
    hardware_ids: (unit.hardware_ids ?? []).join('\n'), software_ids: (unit.software_ids ?? []).join('\n'),
    calibration_ids: (unit.calibration_ids ?? []).join('\n'),
  }));
}

const splitIdentifiers = (value: string) => value.split(/\r?\n|[,;]/).map(item => item.trim()).filter(Boolean);

export default function VehiclesScreen() {
  const { session } = useAuth();
  const token = session?.access_token;
  const [locale, setLocale] = useState<Locale>(session?.user.language ?? 'en');
  const [accounts, setAccounts] = useState<MobileVehicleAccount[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState('');
  const [vehicles, setVehicles] = useState<MobileVehicle[]>([]);
  const [loadingAccounts, setLoadingAccounts] = useState(true);
  const [loadingVehicles, setLoadingVehicles] = useState(false);
  const [saving, setSaving] = useState(false);
  const [reloadVersion, setReloadVersion] = useState(0);
  const [editing, setEditing] = useState<MobileVehicle | null>(null);
  const [draft, setDraft] = useState<VehicleDraft | null>(null);
  const [controlUnits, setControlUnits] = useState<VehicleUnitDraft[]>([]);
  const [baseline, setBaseline] = useState('');
  const [replaceVin, setReplaceVin] = useState(false);
  const [replacePlate, setReplacePlate] = useState(false);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');

  useEffect(() => {
    let active = true;
    if (!token) return () => { active = false; };
    void listMobileVehicleAccounts(token).then(rows => {
      if (!active) return;
      setAccounts(rows);
      setSelectedAccountId(current => current && rows.some(row => row.id === current)
        ? current : rows.length === 1 ? rows[0].id : '');
      if (rows.length) setLoadingVehicles(true);
      setError('');
    }).catch(failure => {
      if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    }).finally(() => { if (active) setLoadingAccounts(false); });
    return () => { active = false; };
  }, [token, locale]);

  useEffect(() => {
    let active = true;
    if (!token || !selectedAccountId) return () => { active = false; };
    void listMobileVehicles(token, selectedAccountId).then(rows => {
      if (active) { setVehicles(rows); setError(''); }
    }).catch(failure => {
      if (active) setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    }).finally(() => { if (active) setLoadingVehicles(false); });
    return () => { active = false; };
  }, [token, locale, selectedAccountId, reloadVersion]);

  const selectedAccount = accounts.find(account => account.id === selectedAccountId);
  const dirty = !!draft && JSON.stringify({ draft, controlUnits, replaceVin, replacePlate }) !== baseline;
  const startCreate = () => {
    const next = emptyDraft();
    setDraft(next); setControlUnits([]); setEditing(null); setReplaceVin(false); setReplacePlate(false);
    setBaseline(JSON.stringify({ draft: next, controlUnits: [], replaceVin: false, replacePlate: false }));
    setConfirmDiscard(false); setError(''); setNotice('');
  };
  const startEdit = (vehicle: MobileVehicle) => {
    const next = draftFrom(vehicle);
    const units = unitDraftsFrom(vehicle);
    setDraft(next); setControlUnits(units); setEditing(vehicle); setReplaceVin(false); setReplacePlate(false);
    setBaseline(JSON.stringify({ draft: next, controlUnits: units, replaceVin: false, replacePlate: false }));
    setConfirmDiscard(false); setError(''); setNotice('');
  };
  const discardEditor = () => {
    setDraft(null); setControlUnits([]); setEditing(null); setConfirmDiscard(false); setReplaceVin(false); setReplacePlate(false);
  };
  const requestCloseEditor = () => {
    if (dirty) setConfirmDiscard(true);
    else discardEditor();
  };
  const change = (key: keyof VehicleDraft, value: string) => setDraft(current => current ? { ...current, [key]: value } : current);

  const save = async () => {
    if (!token || !selectedAccountId || !draft) return;
    if (replaceVin && !draft.vin.trim()) {
      setError(locale === 'el' ? 'Πληκτρολογήστε το νέο VIN πριν την αποθήκευση.' : 'Enter the replacement VIN before saving.');
      return;
    }
    if (replacePlate && !draft.license_plate.trim()) {
      setError(locale === 'el' ? 'Πληκτρολογήστε τη νέα πινακίδα πριν την αποθήκευση.' : 'Enter the replacement plate before saving.');
      return;
    }
    const year = draft.year.trim() ? Number(draft.year) : null;
    const mileage = draft.mileage_km.trim() ? Number(draft.mileage_km) : null;
    if ((year !== null && !Number.isInteger(year)) || (mileage !== null && (!Number.isInteger(mileage) || mileage < 0))) {
      setError(locale === 'el' ? 'Ελέγξτε το έτος και τη χιλιομετρική ένδειξη.' : 'Check the year and mileage values.');
      return;
    }
    const body: MobileVehicleInput = {
      record_version: editing?.record_version,
      make: draft.make.trim(), model: draft.model.trim(), year,
      engine: draft.engine.trim(), transmission: draft.transmission.trim(), fuel_type: draft.fuel_type.trim(),
      ecu_identifier: draft.ecu_identifier.trim(), tcu_identifier: draft.tcu_identifier.trim(),
      technical_control_units: controlUnits.filter(unit => [unit.manufacturer,unit.model,unit.hardware_ids,unit.software_ids,unit.calibration_ids].some(value => value.trim()))
        .map(unit => ({ unit_type: unit.unit_type, manufacturer: unit.manufacturer.trim(), model: unit.model.trim(),
          hardware_ids: splitIdentifiers(unit.hardware_ids), software_ids: splitIdentifiers(unit.software_ids), calibration_ids: splitIdentifiers(unit.calibration_ids) })),
      vin: editing ? replaceVin ? draft.vin.trim().toUpperCase() : editing.vin ?? '' : draft.vin.trim().toUpperCase(),
      license_plate: editing ? replacePlate ? draft.license_plate.trim().toUpperCase() : editing.license_plate ?? '' : draft.license_plate.trim().toUpperCase(),
      registration_country: draft.registration_country.trim().toUpperCase(), mileage_km: mileage,
      modifications: draft.modifications.trim(), technical_details: draft.technical_details.trim(),
    };
    setSaving(true); setError(''); setNotice('');
    try {
      if (editing) await updateMobileVehicle(token, selectedAccountId, editing.id, body);
      else await createMobileVehicle(token, selectedAccountId, body);
      discardEditor(); setNotice(text(locale, 'vehicleSaved')); setReloadVersion(value => value + 1);
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : text(locale, 'offline'));
    } finally { setSaving(false); }
  };

  const accountName = (account: MobileVehicleAccount) => account.business_name || account.name || account.id;
  const multiAccount = accounts.length > 1;
  const changeAccount = (id: string) => {
    setSelectedAccountId(id); setVehicles([]); setLoadingVehicles(true); setError(''); setNotice(''); setReloadVersion(value => value + 1);
  };
  const refresh = () => {
    if (!selectedAccountId) return;
    setLoadingVehicles(true); setReloadVersion(value => value + 1);
  };

  return (
    <AppScreen>
      <BrandHeader eyebrow={text(locale, 'vehicles')} locale={text(locale, 'localeLabel')}
        onToggleLocale={() => setLocale(value => value === 'en' ? 'el' : 'en')} />
      <View style={styles.titleRow}>
        <View style={styles.titleCopy}>
          <Text accessibilityRole="header" style={styles.title}>{text(locale, 'vehicles')}</Text>
          <Text style={styles.subtitle}>{text(locale, 'vehiclesIntro')}</Text>
        </View>
        {selectedAccountId && !draft ? (
          <Pressable accessibilityRole="button" onPress={refresh} style={styles.refreshButton}>
            <Text style={styles.refreshText}>{text(locale, 'refresh')}</Text>
          </Pressable>
        ) : null}
      </View>

      {error ? <ErrorMessage>{error}</ErrorMessage> : null}
      {notice ? <Text accessibilityRole="alert" style={styles.notice}>{notice}</Text> : null}
      {loadingAccounts ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}
      {!loadingAccounts && accounts.length === 0 ? <Card><Text style={styles.muted}>{text(locale, 'vehiclesNoAccounts')}</Text></Card> : null}

      {multiAccount && !draft ? (
        <View style={styles.accountSection}>
          <Text style={styles.sectionTitle}>{text(locale, 'vehiclesChooseAccount')}</Text>
          <View style={styles.accountList}>
            {accounts.map(account => (
              <Pressable key={account.id} accessibilityRole="button" accessibilityState={{ selected: selectedAccountId === account.id }}
                onPress={() => changeAccount(account.id)} style={[styles.accountButton, selectedAccountId === account.id && styles.accountButtonSelected]}>
                <View style={[styles.accountDot, selectedAccountId === account.id && styles.accountDotSelected]} />
                <Text numberOfLines={2} style={styles.accountLabel}>{accountName(account)}</Text>
              </Pressable>
            ))}
          </View>
        </View>
      ) : selectedAccount ? <View style={styles.accountHeading}><Text style={styles.accountName}>{accountName(selectedAccount)}</Text></View> : null}

      {selectedAccount && !selectedAccount.can_write ? <Text style={styles.gateNote}>{text(locale, 'vehicleReadOnly')}</Text> : null}
      {loadingVehicles && selectedAccountId ? <Text style={styles.muted}>{text(locale, 'refreshing')}</Text> : null}

      {draft ? (
        <Card style={styles.editor}>
          <Text accessibilityRole="header" style={styles.sectionTitle}>{text(locale, editing ? 'vehicleEdit' : 'vehicleAdd')}</Text>
          <Text style={styles.formIntro}>{text(locale, 'vehicleIdentifierNote')}</Text>
          <FormField label={`${text(locale, 'vehicleMake')} *`} value={draft.make} onChangeText={value => change('make', value)} autoCapitalize="words" maxLength={80} />
          <FormField label={`${text(locale, 'vehicleModel')} *`} value={draft.model} onChangeText={value => change('model', value)} autoCapitalize="words" maxLength={100} />
          <FormField label={text(locale, 'vehicleYear')} value={draft.year} onChangeText={value => change('year', value)} keyboardType="number-pad" maxLength={4} />
          <FormField label={text(locale, 'vehicleEngine')} value={draft.engine} onChangeText={value => change('engine', value)} maxLength={120} />
          <FormField label={text(locale, 'vehicleTransmission')} value={draft.transmission} onChangeText={value => change('transmission', value)} maxLength={120} />
          <FormField label={text(locale, 'vehicleFuelType')} value={draft.fuel_type} onChangeText={value => change('fuel_type', value)} maxLength={80} />
          <FormField label={text(locale, 'vehicleEcu')} value={draft.ecu_identifier} onChangeText={value => change('ecu_identifier', value)} maxLength={160} />
          <FormField label={text(locale, 'vehicleTcu')} value={draft.tcu_identifier} onChangeText={value => change('tcu_identifier', value)} maxLength={160} />
          {editing?.vin_available && !replaceVin ? (
            <View style={styles.identifierRow}><Text style={styles.identifierValue}>{text(locale, 'vehicleVin')}: {editing.vin}</Text>
              <Pressable accessibilityRole="button" onPress={() => setReplaceVin(true)}><Text style={styles.replaceText}>{text(locale, 'vehicleReplaceVin')}</Text></Pressable></View>
          ) : <FormField label={text(locale, 'vehicleVin')} value={draft.vin} onChangeText={value => change('vin', value.toUpperCase())} autoCapitalize="characters" maxLength={17} />}
          {editing?.license_plate_available && !replacePlate ? (
            <View style={styles.identifierRow}><Text style={styles.identifierValue}>{text(locale, 'vehiclePlate')}: {editing.license_plate}</Text>
              <Pressable accessibilityRole="button" onPress={() => setReplacePlate(true)}><Text style={styles.replaceText}>{text(locale, 'vehicleReplacePlate')}</Text></Pressable></View>
          ) : <FormField label={text(locale, 'vehiclePlate')} value={draft.license_plate} onChangeText={value => change('license_plate', value.toUpperCase())} autoCapitalize="characters" maxLength={30} />}
          {(replaceVin || replacePlate) ? <Text style={styles.formIntro}>{text(locale, 'vehicleIdentifierNote')}</Text> : null}
          <FormField label={text(locale, 'vehicleCountry')} value={draft.registration_country} onChangeText={value => change('registration_country', value.toUpperCase())} autoCapitalize="characters" maxLength={2} />
          <FormField label={text(locale, 'vehicleMileage')} value={draft.mileage_km} onChangeText={value => change('mileage_km', value)} keyboardType="number-pad" maxLength={7} />
          <FormField label={text(locale, 'vehicleModifications')} value={draft.modifications} onChangeText={value => change('modifications', value)} multiline maxLength={2000} style={styles.multiline} />
          <FormField label={text(locale, 'vehicleTechnicalDetails')} value={draft.technical_details} onChangeText={value => change('technical_details', value)} multiline maxLength={2000} style={styles.multiline} />
          <View style={styles.unitsEditor}>
            <Text style={styles.detailHeading}>{text(locale, 'vehicleControlUnits')}</Text>
            {controlUnits.map((unit, index) => (
              <View key={`unit-${index}`} style={styles.unitCard}>
                <Text style={styles.unitHeading}>{text(locale, 'vehicleControlUnits')} {index + 1}</Text>
                <View style={styles.unitTypes}>
                  {(['ecu', 'tcu', 'other'] as const).map(value => (
                    <Pressable key={value} accessibilityRole="button" accessibilityState={{ selected: unit.unit_type === value }}
                      onPress={() => setControlUnits(rows => rows.map((row, rowIndex) => rowIndex === index ? { ...row, unit_type: value } : row))}
                      style={[styles.unitTypeButton, unit.unit_type === value && styles.unitTypeButtonSelected]}>
                      <Text style={[styles.unitTypeText, unit.unit_type === value && styles.unitTypeTextSelected]}>{value.toUpperCase()}</Text>
                    </Pressable>
                  ))}
                </View>
                <FormField label={text(locale, 'vehicleUnitManufacturer')} value={unit.manufacturer} onChangeText={value => setControlUnits(rows => rows.map((row, rowIndex) => rowIndex === index ? { ...row, manufacturer: value } : row))} maxLength={120} />
                <FormField label={text(locale, 'vehicleUnitModel')} value={unit.model} onChangeText={value => setControlUnits(rows => rows.map((row, rowIndex) => rowIndex === index ? { ...row, model: value } : row))} maxLength={120} />
                <FormField label={text(locale, 'vehicleUnitHardwareIds')} value={unit.hardware_ids} onChangeText={value => setControlUnits(rows => rows.map((row, rowIndex) => rowIndex === index ? { ...row, hardware_ids: value } : row))} multiline maxLength={3200} style={styles.multilineSmall} />
                <FormField label={text(locale, 'vehicleUnitSoftwareIds')} value={unit.software_ids} onChangeText={value => setControlUnits(rows => rows.map((row, rowIndex) => rowIndex === index ? { ...row, software_ids: value } : row))} multiline maxLength={3200} style={styles.multilineSmall} />
                <FormField label={text(locale, 'vehicleUnitCalibrationIds')} value={unit.calibration_ids} onChangeText={value => setControlUnits(rows => rows.map((row, rowIndex) => rowIndex === index ? { ...row, calibration_ids: value } : row))} multiline maxLength={3200} style={styles.multilineSmall} />
                <Pressable accessibilityRole="button" onPress={() => setControlUnits(rows => rows.filter((_, rowIndex) => rowIndex !== index))} style={styles.removeUnitButton}>
                  <Text style={styles.replaceText}>{text(locale, 'vehicleRemoveControlUnit')}</Text>
                </Pressable>
              </View>
            ))}
            {controlUnits.length < 20 ? (
              <Pressable accessibilityRole="button" onPress={() => setControlUnits(rows => [...rows, emptyUnit()])} style={styles.addUnitButton}>
                <Text style={styles.replaceText}>＋ {text(locale, 'vehicleAddControlUnit')}</Text>
              </Pressable>
            ) : null}
          </View>
          {confirmDiscard ? (
            <View style={styles.confirmBox}>
              <Text style={styles.confirmTitle}>{text(locale, 'vehicleDiscardTitle')}</Text>
              <Text style={styles.confirmCopy}>{text(locale, 'vehicleDiscardBody')}</Text>
              <Pressable accessibilityRole="button" onPress={discardEditor} style={styles.discardButton}><Text style={styles.discardText}>{text(locale, 'vehicleDiscardConfirm')}</Text></Pressable>
              <QuietButton label={text(locale, 'vehicleDiscardKeep')} onPress={() => setConfirmDiscard(false)} />
            </View>
          ) : (
            <>
              <PrimaryButton busy={saving} label={text(locale, 'vehicleSave')} onPress={() => void save()} />
              <QuietButton label={text(locale, 'vehicleCancel')} onPress={requestCloseEditor} />
            </>
          )}
        </Card>
      ) : null}

      {!draft && selectedAccount?.can_write ? <PrimaryButton label={text(locale, 'vehicleAdd')} onPress={startCreate} /> : null}
      {!draft && !loadingVehicles && selectedAccountId && vehicles.length === 0 ? <Card style={styles.emptyCard}><Text style={styles.muted}>{text(locale, 'vehiclesEmpty')}</Text></Card> : null}
      {!draft ? <View style={styles.vehicleList}>
        {vehicles.map(vehicle => {
          const controlUnits = controlUnitLabel(vehicle);
          return (
            <Card key={vehicle.id} style={styles.vehicleCard}>
              <View style={styles.vehicleHeading}>
                <View style={styles.vehicleMark}><Text style={styles.vehicleMarkText}>R</Text></View>
                <View style={styles.vehicleCopy}>
                  <Text style={styles.vehicleName}>{[vehicle.year, vehicle.make, vehicle.model].filter(Boolean).join(' ')}</Text>
                  <Text style={styles.vehicleMeta}>{[vehicle.engine, vehicle.transmission, vehicle.fuel_type].filter(Boolean).join(' · ') || '—'}</Text>
                </View>
                {selectedAccount?.can_write ? <Pressable accessibilityRole="button" onPress={() => startEdit(vehicle)} style={styles.editButton}><Text style={styles.editText}>{text(locale, 'vehicleEdit')}</Text></Pressable> : null}
              </View>
              <View style={styles.detailsGrid}>
                {vehicle.ecu_identifier ? <Detail label={text(locale, 'vehicleEcu')} value={vehicle.ecu_identifier} /> : null}
                {vehicle.tcu_identifier ? <Detail label={text(locale, 'vehicleTcu')} value={vehicle.tcu_identifier} /> : null}
                {vehicle.registration_country ? <Detail label={text(locale, 'vehicleCountry')} value={vehicle.registration_country} /> : null}
                {vehicle.mileage_km != null ? <Detail label={text(locale, 'vehicleMileage')} value={`${vehicle.mileage_km.toLocaleString(locale === 'el' ? 'el-CY' : 'en-GB')} km`} /> : null}
                {vehicle.vin_available ? <Detail label={text(locale, 'vehicleVin')} value={vehicle.vin || '••••'} /> : null}
                {vehicle.license_plate_available ? <Detail label={text(locale, 'vehiclePlate')} value={vehicle.license_plate || '••••'} /> : null}
              </View>
              {controlUnits ? <View style={styles.controlUnitBox}><Text style={styles.detailLabel}>{text(locale, 'vehicleControlUnits')}</Text><Text style={styles.controlUnitText}>{controlUnits}</Text></View> : null}
              {vehicle.modifications ? <Detail label={text(locale, 'vehicleModifications')} value={vehicle.modifications} full /> : null}
              {vehicle.technical_details ? <Detail label={text(locale, 'vehicleTechnicalDetails')} value={vehicle.technical_details} full /> : null}
            </Card>
          );
        })}
      </View> : null}

      <View style={styles.bottomLink}><Link href="/home" asChild><Pressable><Text style={styles.homeLink}>{text(locale, 'assistantBackHome')}</Text></Pressable></Link></View>
    </AppScreen>
  );
}

function Detail({ label, value, full = false }: { label: string; value: string; full?: boolean }) {
  return <View style={[styles.detailItem, full && styles.detailFull]}><Text style={styles.detailLabel}>{label}</Text><Text style={styles.detailValue}>{value}</Text></View>;
}

const styles = StyleSheet.create({
  titleRow: { flexDirection: 'row', gap: 12, alignItems: 'flex-start', marginBottom: 17 },
  titleCopy: { flex: 1 },
  title: { color: colors.paper, fontSize: 25, lineHeight: 31, fontWeight: '800' },
  subtitle: { color: colors.muted, fontSize: 12, lineHeight: 18, marginTop: 5 },
  refreshButton: { minHeight: 36, borderWidth: 1, borderColor: colors.line, borderRadius: 12, justifyContent: 'center', paddingHorizontal: 10 },
  refreshText: { color: colors.accent, fontSize: 10, fontWeight: '800' },
  muted: { color: colors.muted, fontSize: 12, lineHeight: 18 },
  notice: { color: colors.good, fontSize: 13, marginBottom: 10 },
  accountSection: { marginTop: 14 },
  sectionTitle: { color: colors.paper, fontSize: 15, fontWeight: '700', marginBottom: 10 },
  accountList: { gap: 8 },
  accountButton: { minHeight: 50, padding: 12, borderRadius: 14, borderWidth: 1, borderColor: colors.line, backgroundColor: colors.panel, flexDirection: 'row', alignItems: 'center', gap: 10 },
  accountButtonSelected: { borderColor: colors.accent },
  accountDot: { width: 15, height: 15, borderRadius: 8, borderWidth: 1.5, borderColor: colors.muted },
  accountDotSelected: { backgroundColor: colors.accent, borderColor: colors.accent },
  accountLabel: { color: colors.paper, fontSize: 12, fontWeight: '600', flex: 1 },
  accountHeading: { marginTop: 16, marginBottom: 8 },
  accountName: { color: colors.paper, fontSize: 16, fontWeight: '700' },
  gateNote: { color: colors.muted, backgroundColor: colors.panel, borderRadius: 12, padding: 12, marginTop: 10, fontSize: 11, lineHeight: 17 },
  editor: { marginTop: 14 },
  formIntro: { color: colors.muted, fontSize: 11, lineHeight: 16, marginBottom: 14 },
  multiline: { minHeight: 100, paddingTop: 12, textAlignVertical: 'top' },
  multilineSmall: { minHeight: 66, paddingTop: 10, textAlignVertical: 'top' },
  unitsEditor: { marginTop: 6, marginBottom: 12 },
  detailHeading: { color: colors.paper, fontSize: 13, fontWeight: '700', marginBottom: 9 },
  unitCard: { borderWidth: 1, borderColor: colors.line, borderRadius: 15, backgroundColor: '#141C18', padding: 12, marginBottom: 10 },
  unitHeading: { color: colors.paper, fontSize: 12, fontWeight: '700', marginBottom: 9 },
  unitTypes: { flexDirection: 'row', gap: 7, marginBottom: 12 },
  unitTypeButton: { minHeight: 34, borderWidth: 1, borderColor: colors.line, borderRadius: 10, justifyContent: 'center', paddingHorizontal: 10 },
  unitTypeButtonSelected: { borderColor: colors.accent, backgroundColor: '#26352C' },
  unitTypeText: { color: colors.muted, fontSize: 10, fontWeight: '700' },
  unitTypeTextSelected: { color: colors.accent },
  removeUnitButton: { alignSelf: 'flex-start', minHeight: 38, justifyContent: 'center', paddingHorizontal: 4 },
  addUnitButton: { minHeight: 46, borderWidth: 1, borderColor: colors.line, borderRadius: 13, alignItems: 'center', justifyContent: 'center' },
  identifierRow: { borderWidth: 1, borderColor: colors.line, backgroundColor: '#121A16', borderRadius: 14, padding: 13, marginBottom: 15, gap: 9 },
  identifierValue: { color: colors.paper, fontSize: 13 },
  replaceText: { color: colors.accent, fontSize: 12, fontWeight: '700' },
  confirmBox: { borderWidth: 1, borderColor: '#6C5349', borderRadius: 15, backgroundColor: '#241E1B', padding: 14, marginTop: 8 },
  confirmTitle: { color: colors.paper, fontSize: 14, fontWeight: '800' },
  confirmCopy: { color: colors.muted, fontSize: 12, lineHeight: 17, marginTop: 6 },
  discardButton: { minHeight: 45, borderRadius: 13, backgroundColor: '#54352D', alignItems: 'center', justifyContent: 'center', marginTop: 12 },
  discardText: { color: colors.paper, fontSize: 13, fontWeight: '700' },
  emptyCard: { marginTop: 12 },
  vehicleList: { gap: 10, marginTop: 13 },
  vehicleCard: { padding: 16 },
  vehicleHeading: { flexDirection: 'row', alignItems: 'center', gap: 11 },
  vehicleMark: { height: 40, width: 40, borderRadius: 13, backgroundColor: '#29382F', alignItems: 'center', justifyContent: 'center' },
  vehicleMarkText: { color: colors.accent, fontWeight: '900', fontSize: 17 },
  vehicleCopy: { flex: 1 },
  vehicleName: { color: colors.paper, fontSize: 15, fontWeight: '800' },
  vehicleMeta: { color: colors.muted, fontSize: 10, marginTop: 4 },
  editButton: { borderWidth: 1, borderColor: colors.line, borderRadius: 11, paddingVertical: 8, paddingHorizontal: 9 },
  editText: { color: colors.accent, fontSize: 10, fontWeight: '800' },
  detailsGrid: { flexDirection: 'row', flexWrap: 'wrap', gap: 10, marginTop: 15 },
  detailItem: { minWidth: '45%', flexGrow: 1, marginTop: 10 },
  detailFull: { width: '100%' },
  detailLabel: { color: colors.muted, fontSize: 9, fontWeight: '700', letterSpacing: 0.4, textTransform: 'uppercase' },
  detailValue: { color: colors.paper, fontSize: 12, lineHeight: 17, marginTop: 4 },
  controlUnitBox: { borderTopWidth: 1, borderTopColor: colors.line, paddingTop: 12, marginTop: 14 },
  controlUnitText: { color: colors.paper, fontSize: 11, lineHeight: 17, marginTop: 5 },
  bottomLink: { alignItems: 'center', marginTop: 22, marginBottom: 7 },
  homeLink: { color: colors.accent, fontSize: 13, fontWeight: '700' },
});

