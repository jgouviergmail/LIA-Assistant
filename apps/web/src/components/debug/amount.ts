/** Validate decimal ledger text for display; never reprice or aggregate recorded money. */
export function billedAmount(value: unknown): number | null {
  if (
    typeof value !== 'string' ||
    value.length > 128 ||
    !/^\d+(?:\.\d+)?(?:[eE][+-]?\d+)?$/.test(value)
  )
    return null;
  const amount = Number(value);
  return Number.isFinite(amount) ? amount : null;
}
