"use client";

import Image from "next/image";
import { type FormEvent, useRef, useState } from "react";

import ParticipantsStep, { type ParticipantSnapshot } from "./participants-step";
import styles from "./receipt-review.module.css";
import SplitConfiguration from "./split-configuration";
import type { ConfirmedReceipt } from "../split-display";
import type { SplitStep } from "./split-flow";

type ExtractedField = {
  type: string;
  label: string;
  text: string;
  confidence: number | null;
  needs_review: boolean;
};

export type PhotoAnalysis = {
  summary: ExtractedField[];
  items: ExtractedField[][];
  preview: { jpeg_base64: string; width: number; height: number };
};

type ReceiptReviewProps = {
  receiptId: string;
  step: SplitStep;
  onStepChange: (step: SplitStep) => void;
} & (
  | { analysis: PhotoAnalysis; manual?: never }
  | { analysis?: never; manual: { merchant: string; total: string } }
);

type ReviewResult = {
  receipt_id: string;
  subtotal_minor: number | null;
  adjustments_minor: number | null;
  total_minor: number | null;
  difference_minor: number | null;
  issues: string[];
  warnings: string[];
  confirmed: boolean;
  receipt: ConfirmedReceipt | null;
};

const categories = ["Food & drink", "Groceries", "Travel", "Shopping", "Entertainment", "Other"];
const adjustmentLabels = { tax: "Tax", tip: "Tip", fee: "Fee", discount: "Discount" };
type AdjustmentKind = keyof typeof adjustmentLabels;
const adjustmentTypes: Record<string, AdjustmentKind | undefined> = {
  TAX: "tax",
  GRATUITY: "tip",
  SERVICE_CHARGE: "fee",
  SHIPPING_HANDLING_CHARGE: "fee",
  DISCOUNT: "discount",
};

type ItemRow = { id: number; fields: ExtractedField[] };
type ChargeRow = { id: number; kind: AdjustmentKind; field?: ExtractedField };

const dollars = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD" });

function showAmount(amount: number | null) {
  return amount === null ? "—" : dollars.format(amount / 100);
}

function detected(fields: ExtractedField[], type: string) {
  return fields.find((field) => field.type === type);
}

function ReviewInput({
  label,
  name,
  field,
  initialValue,
  decimal = false,
}: {
  label: string;
  name: string;
  field?: ExtractedField;
  initialValue?: string;
  decimal?: boolean;
}) {
  const [reviewed, setReviewed] = useState(false);
  return (
    <label className={styles.field}>
      <span>{label}</span>
      <input
        name={name}
        defaultValue={initialValue ?? field?.text ?? ""}
        maxLength={decimal ? 32 : 200}
        inputMode={decimal ? "decimal" : "text"}
        onChange={() => setReviewed(true)}
      />
      {field?.needs_review && !reviewed && (
        <small className={styles.flag}>
          {field.confidence === null ? "Check OCR value" : `Check OCR value · ${Math.round(field.confidence)}%`}
        </small>
      )}
    </label>
  );
}

export default function ReceiptReview({
  receiptId,
  analysis,
  manual,
  step,
  onStepChange,
}: ReceiptReviewProps) {
  const summary = analysis?.summary ?? [];
  const [items, setItems] = useState<ItemRow[]>(() =>
    (analysis?.items.length ? analysis.items : [[]]).map((fields, id) => ({ id, fields })),
  );
  const [charges, setCharges] = useState<ChargeRow[]>(() =>
    summary.flatMap((field, id) => {
      const kind = adjustmentTypes[field.type];
      return kind ? [{ id, kind, field }] : [];
    }),
  );
  const nextItem = useRef(items.length);
  const nextCharge = useRef(summary.length);
  const [result, setResult] = useState<ReviewResult | null>(null);
  const [participants, setParticipants] = useState<ParticipantSnapshot | null>(null);
  const [requestError, setRequestError] = useState<string | null>(null);
  const [checking, setChecking] = useState(false);
  const canConfirm = result && result.issues.length === 0 && result.difference_minor === 0;

  function clearCheck() {
    setResult(null);
    setRequestError(null);
  }

  async function check(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (checking) return;
    const submitting = event.nativeEvent as SubmitEvent;
    const confirm = submitting.submitter?.getAttribute("value") === "confirm";
    const data = new FormData(event.currentTarget);
    const value = (name: string) => String(data.get(name) ?? "").trim();
    const review = {
      merchant: value("merchant"),
      date: value("date"),
      category: value("category"),
      printed_subtotal: value("subtotal"),
      printed_total: value("total"),
      items: items.map(({ id }) => ({
        description: value(`item-${id}-description`),
        quantity: value(`item-${id}-quantity`),
        unit_price: value(`item-${id}-unit-price`),
        line_total: value(`item-${id}-line-total`),
      })),
      adjustments: charges.map(({ id }) => ({
        kind: value(`charge-${id}-kind`),
        description: value(`charge-${id}-label`),
        amount: value(`charge-${id}-amount`),
      })),
      confirm,
    };

    setChecking(true);
    setRequestError(null);
    try {
      const response = await fetch(`/api/receipts/${receiptId}/review`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(review),
      });
      const checked = await response.json().catch(() => null);
      if (response.ok && checked?.receipt_id === receiptId && Array.isArray(checked.issues)) {
        setResult(checked);
      } else {
        setRequestError(typeof checked?.detail === "string" ? checked.detail : "Could not check the receipt.");
      }
    } catch {
      setRequestError("Could not reach the receipt API. Try again.");
    } finally {
      setChecking(false);
    }
  }

  const preview = analysis?.preview;
  return (
    <>
      <section className={styles.review} aria-labelledby="receipt-review-title" hidden={step >= 3}>
        <h2 id="receipt-review-title">Review your receipt</h2>
        <div className={preview ? styles.columns : undefined}>
          {preview && (
            <figure className={styles.preview}>
              <figcaption>Receipt photo</figcaption>
              <Image
                src={`data:image/jpeg;base64,${preview.jpeg_base64}`}
                alt="Uploaded receipt for comparison with the editable fields"
                width={preview.width}
                height={preview.height}
                unoptimized
              />
            </figure>
          )}

          <form onSubmit={check} onChange={clearCheck}>
            <fieldset className={styles.editor} disabled={checking}>
              <legend className={styles.srOnly}>Editable receipt details</legend>
              {analysis && summary.length === 0 && analysis.items.length === 0 && (
                <p className={styles.help}>No details were detected. Enter them from the receipt photo.</p>
              )}
              <div className={styles.details}>
                <ReviewInput
                  name="merchant"
                  label="Merchant"
                  field={detected(summary, "VENDOR_NAME")}
                  initialValue={manual?.merchant}
                />
                <ReviewInput name="date" label="Receipt date" field={detected(summary, "INVOICE_RECEIPT_DATE")} />
                <label className={styles.field}>
                  <span>Category</span>
                  <select name="category" defaultValue="">
                    <option value="">Choose a category</option>
                    {categories.map((category) => <option key={category}>{category}</option>)}
                  </select>
                </label>
              </div>

              <section className={styles.formSection} aria-label="Receipt line items">
                <h3>Line items</h3>
                <p className={styles.help}>Enter a line total, or enter both quantity and unit price.</p>
                {items.map(({ id, fields }, index) => (
                  <fieldset className={styles.entry} key={id}>
                    <legend>Item {index + 1}</legend>
                    <ReviewInput name={`item-${id}-description`} label="Description" field={detected(fields, "ITEM")} />
                    <div className={styles.amounts}>
                      <ReviewInput name={`item-${id}-quantity`} label="Quantity" field={detected(fields, "QUANTITY")} decimal />
                      <ReviewInput name={`item-${id}-unit-price`} label="Unit price" field={detected(fields, "UNIT_PRICE")} decimal />
                      <ReviewInput name={`item-${id}-line-total`} label="Line total" field={detected(fields, "PRICE")} decimal />
                    </div>
                    <button
                      type="button"
                      className={styles.textButton}
                      onClick={() => {
                        setItems(items.filter((item) => item.id !== id));
                        clearCheck();
                      }}
                    >
                      Remove item
                    </button>
                  </fieldset>
                ))}
                <button type="button" className={styles.textButton} onClick={() => {
                  const id = nextItem.current++;
                  setItems([...items, { id, fields: [] }]);
                  clearCheck();
                }}>
                  + Add item
                </button>
              </section>

              <section className={styles.formSection} aria-label="Taxes, tips, fees, and discounts">
                <h3>Charges and discounts</h3>
                {charges.map(({ id, kind, field }, index) => (
                  <fieldset className={styles.entry} key={id}>
                    <legend>Adjustment {index + 1}</legend>
                    <div className={styles.amounts}>
                      <label className={styles.field}>
                        <span>Type</span>
                        <select name={`charge-${id}-kind`} defaultValue={kind}>
                          {Object.entries(adjustmentLabels).map(([key, label]) => (
                            <option key={key} value={key}>{label}</option>
                          ))}
                        </select>
                      </label>
                      <ReviewInput name={`charge-${id}-label`} label="Label" initialValue={field?.label ?? ""} />
                      <ReviewInput name={`charge-${id}-amount`} label="Amount" field={field} decimal />
                    </div>
                    <button type="button" className={styles.textButton} onClick={() => {
                      setCharges(charges.filter((charge) => charge.id !== id));
                      clearCheck();
                    }}>
                      Remove adjustment
                    </button>
                  </fieldset>
                ))}
                <button type="button" className={styles.textButton} onClick={() => {
                  const id = nextCharge.current++;
                  setCharges([...charges, { id, kind: "fee" }]);
                  clearCheck();
                }}>
                  + Add adjustment
                </button>
              </section>

              <section className={styles.formSection} aria-label="Printed receipt totals">
                <h3>Totals on the receipt (USD)</h3>
                <div className={styles.totals}>
                  <ReviewInput name="subtotal" label="Printed subtotal (optional)" field={detected(summary, "SUBTOTAL")} decimal />
                  <ReviewInput
                    name="total"
                    label="Printed total"
                    field={detected(summary, "TOTAL")}
                    initialValue={manual?.total}
                    decimal
                  />
                </div>
              </section>

              <div className={styles.actions}>
                <button type="submit" value="check">{checking ? "Checking…" : "Check totals"}</button>
                <button type="submit" value="confirm" disabled={!canConfirm || result.confirmed}>
                  Confirm receipt
                </button>
                {result?.receipt && (
                  <button type="button" onClick={() => onStepChange(3)}>
                    Continue to participants
                  </button>
                )}
              </div>
            </fieldset>
            {requestError && <p className={styles.flag} role="alert">{requestError}</p>}
            {result && (
              <div className={styles.result} role="status">
                <dl>
                  <div><dt>Calculated subtotal</dt><dd>{showAmount(result.subtotal_minor)}</dd></div>
                  <div><dt>Adjustments</dt><dd>{showAmount(result.adjustments_minor)}</dd></div>
                  <div><dt>Calculated total</dt><dd>{showAmount(result.total_minor)}</dd></div>
                  <div><dt>Difference from receipt</dt><dd>{showAmount(result.difference_minor)}</dd></div>
                </dl>
                {result.issues.length > 0 && (
                  <ul className={styles.flag}>
                    {result.issues.map((issue) => <li key={issue}>{issue}</li>)}
                  </ul>
                )}
                {result.warnings.length > 0 && (
                  <ul className={styles.flag}>
                    {result.warnings.map((warning) => <li key={warning}>{warning}</li>)}
                  </ul>
                )}
                {canConfirm && (
                  <p>{result.confirmed ? "Receipt confirmed." : "Totals match. Confirm when you’re ready."}</p>
                )}
              </div>
            )}
          </form>
        </div>
      </section>
      <div hidden={step !== 3 || !result?.confirmed}>
        <ParticipantsStep
          receiptId={receiptId}
          onBack={() => onStepChange(2)}
          onContinue={(selection) => {
            if (!result?.receipt) return;
            setParticipants(selection);
            onStepChange(4);
          }}
        />
      </div>
      {result?.receipt && participants && (
        <div hidden={step < 4}>
          <SplitConfiguration
            key={JSON.stringify([
              participants.include_host,
              ...participants.guests.map(({ number }) => number),
            ])}
            receiptId={receiptId}
            receipt={result.receipt}
            participants={participants}
            reviewingInvites={step === 5}
            onReviewChange={(reviewing) => onStepChange(reviewing ? 5 : 4)}
            onBack={() => onStepChange(3)}
          />
        </div>
      )}
    </>
  );
}
