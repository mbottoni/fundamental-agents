/** An amount with its currency, such as "USD 1,234.50". */
export function formatAmount(value: number, currency?: string | null): string {
  const amount = value.toLocaleString(undefined, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
  return currency ? `${currency} ${amount}` : amount;
}
