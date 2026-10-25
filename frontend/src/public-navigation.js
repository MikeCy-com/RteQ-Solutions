export function visiblePublicNavigation(items) {
  return (Array.isArray(items) ? items : []).filter(item =>
    item?.id !== 'partners' && item?.path !== '/partners'
  );
}
