// A failed monitor request is not evidence that the underlying services are down.
export function freshStatus(data, now = Date.now()) {
  const at = Date.parse(data?.at || '');
  return Boolean(data && !data.stale && Number.isFinite(at) && now >= at && now - at <= 150000);
}

export function statusLevel(data, { error = false, offline = false, slow = false, now = Date.now() } = {}) {
  if (offline) return 'unavailable';
  if (error || !freshStatus(data, now)) return 'warning';
  if (data.state === 'unavailable') return 'unavailable';
  return slow ? 'warning' : data.state === 'operational' ? 'operational' : 'warning';
}

export function currentStatus(data, now = Date.now()) {
  if (!data || freshStatus(data, now)) return data;
  // Retain the last observation time but do not display old green/red rows as live evidence.
  return {...data, stale:true, state:'warning', services:Object.fromEntries(
    Object.keys(data.services || {}).map(key=>[key,{state:'warning',reason:'not_checked',ms:null}])
  )};
}
