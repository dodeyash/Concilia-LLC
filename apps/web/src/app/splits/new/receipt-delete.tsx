"use client";

import { useId, useRef, useState } from "react";

import styles from "./receipt-input.module.css";

export default function ReceiptDelete({
  receiptId,
  objectKey,
  onDeleted,
}: {
  receiptId: string;
  objectKey: string;
  onDeleted: (receiptId: string) => void;
}) {
  const confirmationId = useId();
  const trigger = useRef<HTMLButtonElement>(null);
  const cancel = useRef<HTMLButtonElement>(null);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  function close() {
    setConfirming(false);
    setError(null);
    trigger.current?.focus();
  }

  async function deleteReceipt() {
    if (!confirming || deleting) return;
    setError(null);
    setDeleting(true);
    try {
      const response = await fetch(`/api/receipts/${receiptId}`, {
        method: "DELETE",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ object_key: objectKey }),
      });
      if (response.status === 204) {
        onDeleted(receiptId);
      } else {
        const result = await response.json().catch(() => null);
        setError(typeof result?.detail === "string" ? result.detail : "Could not delete the receipt.");
      }
    } catch {
      setError("Could not reach the receipt API. Try again.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <>
      <button
        ref={trigger}
        type="button"
        className={styles.deleteLink}
        aria-expanded={confirming}
        aria-controls={confirming ? confirmationId : undefined}
        disabled={deleting}
        onClick={() => {
          if (confirming) {
            close();
          } else {
            setConfirming(true);
            requestAnimationFrame(() => cancel.current?.focus());
          }
        }}
      >
        Delete receipt
      </button>
      {confirming && (
        <div id={confirmationId} className={styles.deleteConfirmation}>
          <p>Delete this receipt from storage and clear its review?</p>
          <div className={styles.deleteActions}>
            <button
              ref={cancel}
              type="button"
              className={styles.replaceButton}
              disabled={deleting}
              onClick={close}
            >
              Cancel
            </button>
            <button
              type="button"
              className={styles.deleteConfirmButton}
              disabled={deleting}
              onClick={deleteReceipt}
            >
              {deleting ? "Deleting…" : "Delete uploaded receipt"}
            </button>
          </div>
          {error && <p className={styles.fileError} role="alert">{error}</p>}
        </div>
      )}
    </>
  );
}
