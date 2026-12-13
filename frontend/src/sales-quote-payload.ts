const linePayload = (line: any) => ({
  product_id: line.product_id,
  variant_id: line.variant_id || null,
  quantity: Number(line.quantity),
  unit_price_minor: line.unit_price_minor === '' || line.unit_price_minor == null ? null : Number(line.unit_price_minor),
});

export const quoteCommercialPayload = (editor: any) => ({
  discount_minor: Number(editor.discount_minor || 0),
  lines: editor.lines.map(linePayload),
  alternatives: (editor.alternatives || []).map((option: any) => ({
    title: option.title,
    discount_minor: Number(option.discount_minor || 0),
    lines: option.lines.map(linePayload),
  })),
});
