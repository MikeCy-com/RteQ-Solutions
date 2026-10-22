const amountMinor = (value: unknown) => Math.round((Number(value) || 0) * 100);

const linePayload = (line: any) => ({
  product_id: line.product_id,
  variant_id: line.variant_id || null,
  quantity: Number(line.quantity),
  unit_price_minor: line.unit_price === '' || line.unit_price == null ? null : amountMinor(line.unit_price),
});

export const quoteCommercialPayload = (editor: any) => ({
  discount_minor: amountMinor(editor.discount_amount),
  lines: editor.lines.map(linePayload),
  alternatives: (editor.alternatives || []).map((option: any) => ({
    title: option.title,
    discount_minor: amountMinor(option.discount_amount),
    lines: option.lines.map(linePayload),
  })),
});
