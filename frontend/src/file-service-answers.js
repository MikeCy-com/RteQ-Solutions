export function fileOrderAnswerGroups(items = [], answers = {}, local = value => value, labels = {}) {
  const values = answers || {};
  return (items || []).map(item => {
    const localizedName = local(item.name);
    return {
      id: item.id,
      name: typeof localizedName === 'string' && localizedName ? localizedName : (typeof item.name === 'string' ? item.name : item.name?.en) || item.id,
      answers: (item.fields || []).flatMap(field => {
        const key = `${item.service_id}:${field.key}`;
        if (!Object.prototype.hasOwnProperty.call(values, key)) return [];
        const value = values[key];
        if (value === null || value === undefined || !['string', 'number', 'boolean'].includes(typeof value)) return [];
        if (typeof value === 'string' && !value.trim()) return [];
        const localizedLabel = local(field.label);
        return [{
          key,
          label: typeof localizedLabel === 'string' && localizedLabel ? localizedLabel : field.key,
          value: typeof value === 'boolean' ? (value ? labels.yes : labels.no) : String(value),
        }];
      }),
    };
  }).filter(group => group.answers.length > 0);
}
