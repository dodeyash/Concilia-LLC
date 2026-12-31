"use client";

import { useState } from "react";

import ReceiptReview, { type PhotoAnalysis } from "./receipt-review";
import styles from "./receipt-input.module.css";
import type { SplitStep } from "./split-flow";

export default function ReceiptAnalysis({
  receiptId,
  objectKey,
  step,
  onStepChange,
}: {
  receiptId: string;
  objectKey: string;
  step: SplitStep;
  onStepChange: (step: SplitStep) => void;
}) {
  const [analysis, setAnalysis] = useState<PhotoAnalysis | null>(null);
  const [processing, setProcessing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function extract() {
    setError(null);
    setProcessing(true);
    try {
      const response = await fetch(`/api/receipts/${receiptId}/analysis`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ object_key: objectKey }),
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        setError(typeof payload?.detail === "string" ? payload.detail : "Receipt extraction failed.");
      } else if (
        Array.isArray(payload?.summary) &&
        Array.isArray(payload?.items) &&
        typeof payload?.preview?.jpeg_base64 === "string"
      ) {
        setAnalysis(payload);
      } else {
        setError("The receipt API returned an unexpected response. Try again.");
      }
    } catch {
      setError("Could not reach the receipt API. Try again.");
    } finally {
      setProcessing(false);
    }
  }

  if (objectKey.endsWith(".pdf")) {
    return <p className={styles.inputPanel}>PDF saved. Extraction currently supports photos.</p>;
  }

  if (analysis) {
    return (
      <ReceiptReview
        receiptId={receiptId}
        analysis={analysis}
        step={step}
        onStepChange={onStepChange}
      />
    );
  }

  return (
    <section className={styles.inputPanel} aria-label="Receipt extraction">
      <button
        type="button"
        className={styles.browseButton}
        disabled={processing}
        onClick={extract}
      >
        {processing ? "Extracting receipt details…" : error ? "Retry extraction" : "Extract receipt details"}
      </button>
      {error && <p className={styles.fileError} role="alert">{error}</p>}
    </section>
  );
}
