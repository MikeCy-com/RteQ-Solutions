// A failed monitor request is not evidence that the underlying services are down.
export function statusLevel(data, { error = false, offline = false, slow = false, now = Date.now() } = {}) {
  if (offline) return 'unavailable';
  const at = Date.parse(data?.at || '');
  if (error || !data || data.stale || !Number.isFinite(at) || now < at || now - at > 150000) return 'warning';
  if (data.state === 'unavailable') return 'unavailable';
  return slow ? 'warning' : data.state === 'operational' ? 'operational' : 'warning';
}
