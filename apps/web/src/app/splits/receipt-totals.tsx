import { money, type AdjustmentAmount } from "./split-display";
import styles from "./new/split-configuration.module.css";

export default function ReceiptTotals({
  total,
  adjustments,
}: {
  total: number;
  adjustments: AdjustmentAmount[];
}) {
  const amounts = { tax: 0, tip: 0, fee: 0, discount: 0 };
  for (const { kind, amount_minor } of adjustments) amounts[kind] += amount_minor;
  const subtotal = total - amounts.tax - amounts.tip - amounts.fee - amounts.discount;

  return (
    <dl>
      <div><dt>Item subtotal</dt><dd>{money(subtotal)}</dd></div>
      <div><dt>Tax</dt><dd>{money(amounts.tax)}</dd></div>
      <div><dt>Tip</dt><dd>{money(amounts.tip)}</dd></div>
      {amounts.fee !== 0 && <div><dt>Fees</dt><dd>{money(amounts.fee)}</dd></div>}
      {amounts.discount !== 0 && <div><dt>Discounts</dt><dd>{money(amounts.discount)}</dd></div>}
      <div className={styles.total}><dt>Receipt total</dt><dd>{money(total)}</dd></div>
    </dl>
  );
}
