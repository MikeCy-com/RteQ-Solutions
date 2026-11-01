export function visiblePublicNavigation(items) {
  return (Array.isArray(items) ? items : []).filter(item =>
    item?.id !== 'partners' && item?.path !== '/partners'
  );
}


// Removes repeated destinations (same path) across footer columns, keeping the first
// occurrence, and drops columns that end up empty.
export function dedupeFooterColumns(columns) {
  const seen = new Set();
  return (Array.isArray(columns) ? columns : [])
    .map(column => ({
      ...column,
      links: (Array.isArray(column?.links) ? column.links : []).filter(link => {
        const key = typeof link?.path === 'string' ? (link.path.replace(/\/$/, '') || '/') : '';
        if (!key || seen.has(key)) return false;
        seen.add(key);
        return true;
      }),
    }))
    .filter(column => column.links.length > 0);
}
