"use client";

import {
  type ChangeEvent,
  type DragEvent,
  type FormEvent,
  useRef,
  useState,
} from "react";

import styles from "./receipt-input.module.css";
import ReceiptAnalysis from "./receipt-analysis";
import ReceiptDelete from "./receipt-delete";
import ReceiptReview from "./receipt-review";
import type { SplitStep } from "./split-flow";

type InputMethod = "camera" | "upload" | "paste" | "manual";
type FileMethod = Extract<InputMethod, "camera" | "upload">;
type Attachment = {
  method: FileMethod;
  file: File;
  id: string;
  objectKey?: string;
};

const maxReceiptMegabytes = Number(process.env.NEXT_PUBLIC_RECEIPT_UPLOAD_LIMIT_MB ?? 10);
const maxReceiptBytes = maxReceiptMegabytes * 1024 * 1024;
const acceptedExtensions = [".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp", ".pdf"];
const acceptedMimeTypes = [
  "image/jpeg",
  "image/png",
  "image/heic",
  "image/heif",
  "image/webp",
  "application/pdf",
];
const acceptedFiles = [...acceptedMimeTypes, ...acceptedExtensions];
const acceptedPhotos = acceptedFiles.filter((value) => !value.endsWith("pdf"));

const options: Array<{
  id: InputMethod;
  icon: string;
  title: string;
  description: string;
}> = [
  {
    id: "camera",
    icon: "◉",
    title: "Take a photo",
    description: "Use your phone or computer camera to capture the receipt.",
  },
  {
    id: "upload",
    icon: "↑",
    title: "Upload an image or PDF",
    description: "Drag in a file or choose one from your computer.",
  },
  {
    id: "paste",
    icon: "≡",
    title: "Paste receipt text",
    description: "Paste text copied from an email, message or digital receipt.",
  },
  {
    id: "manual",
    icon: "+",
    title: "Enter expense manually",
    description: "Start with the merchant and total, then add the line items.",
  },
];

function formatFileSize(bytes: number) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export default function ReceiptInput({
  step,
  onStepChange,
}: {
  step: SplitStep;
  onStepChange: (step: SplitStep) => void;
}) {
  const cameraInput = useRef<HTMLInputElement>(null);
  const uploadInput = useRef<HTMLInputElement>(null);
  const dragDepth = useRef(0);
  const activeAttachment = useRef<string | null>(null);
  const [method, setMethod] = useState<InputMethod | null>(null);
  const [attachment, setAttachment] = useState<Attachment | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [receiptText, setReceiptText] = useState("");
  const [merchant, setMerchant] = useState("");
  const [total, setTotal] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [manualReviewId, setManualReviewId] = useState<string | null>(null);
  const selected = attachment?.method === method ? attachment : null;
  const file = selected?.file;
  const stored = Boolean(selected?.objectKey);

  function chooseMethod(nextMethod: InputMethod) {
    const active = attachment?.method === nextMethod ? attachment : null;
    activeAttachment.current = active?.id ?? null;
    if (nextMethod !== method) setManualReviewId(null);
    const continuingManualReview = nextMethod === "manual" && nextMethod === method && manualReviewId;
    onStepChange(active?.objectKey || continuingManualReview ? 2 : 1);
    setMethod(nextMethod);
    setConfirmed(false);
    setFileError(null);
    dragDepth.current = 0;
    setDragging(false);
    if (nextMethod === "camera" && !(attachment?.method === "camera" && attachment.objectKey)) {
      cameraInput.current?.click();
    }
  }

  function selectFile(files: FileList, source: FileMethod) {
    if (uploading || files.length === 0) return;

    const nextFile = files[0];
    const acceptedTypes = source === "camera" ? acceptedPhotos : acceptedFiles;
    const name = nextFile.name.toLowerCase();
    const supported =
      acceptedTypes.includes(nextFile.type) ||
      (["", "application/octet-stream"].includes(nextFile.type) &&
        acceptedTypes.some((type) => type.startsWith(".") && name.endsWith(type)));

    let error = null;
    if (files.length > 1) {
      error = "Choose one receipt file at a time.";
    } else if (!supported) {
      error = source === "camera"
        ? "Choose a JPG, PNG, HEIC, HEIF, or WebP photo."
        : "Choose a JPG, PNG, HEIC, HEIF, WebP, or PDF.";
    } else if (nextFile.size === 0) {
      error = "This file is empty. Choose another receipt.";
    } else if (nextFile.size > maxReceiptBytes) {
      error = `Choose a receipt file of ${maxReceiptMegabytes} MB or less.`;
    }

    setFileError(error);
    setConfirmed(false);
    const next = error ? null : { method: source, file: nextFile, id: crypto.randomUUID() };
    activeAttachment.current = next?.id ?? null;
    setAttachment(next);
    onStepChange(1);
  }

  function receiveFile(event: ChangeEvent<HTMLInputElement>, source: FileMethod) {
    const input = event.currentTarget;
    if (input.files) selectFile(input.files, source);
    input.value = "";
  }

  function enterDropZone(event: DragEvent<HTMLElement>) {
    if (!event.dataTransfer.types.includes("Files")) return;
    event.preventDefault();
    dragDepth.current += 1;
    setDragging(true);
  }

  function leaveDropZone() {
    dragDepth.current = Math.max(0, dragDepth.current - 1);
    if (dragDepth.current === 0) setDragging(false);
  }

  function dropFile(event: DragEvent<HTMLElement>) {
    event.preventDefault();
    dragDepth.current = 0;
    setDragging(false);
    selectFile(event.dataTransfer.files, "upload");
  }

  const ready =
    Boolean(file) ||
    (method === "paste" && receiptText.trim().length > 0) ||
    (method === "manual" &&
      merchant.trim().length > 0 &&
      Number(total) > 0);

  async function confirm(event: FormEvent) {
    event.preventDefault();
    if (!ready || uploading || stored) return;
    if (!selected) {
      if (method === "manual") {
        setManualReviewId(crypto.randomUUID());
        onStepChange(2);
        return;
      }
      setConfirmed(true);
      return;
    }

    setFileError(null);
    setUploading(true);
    try {
      const response = await fetch(`/api/receipts/${selected.id}`, {
        method: "PUT",
        body: selected.file,
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok) {
        setFileError(typeof payload?.detail === "string" ? payload.detail : "Upload failed.");
        return;
      }
      if (payload?.receipt_id !== selected.id || typeof payload?.object_key !== "string") {
        setFileError("The API did not confirm that the receipt was saved. Try again.");
        return;
      }
      setAttachment({ ...selected, objectKey: payload.object_key });
      onStepChange(2);
    } catch {
      setFileError("Could not reach the receipt API. Try again.");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div className={styles.form}>
      <form onSubmit={confirm} hidden={step >= 3}>
        <input
          ref={cameraInput}
          className={styles.hiddenInput}
          type="file"
          accept={acceptedPhotos.join(",")}
          capture="environment"
          onChange={(event) => receiveFile(event, "camera")}
          tabIndex={-1}
          aria-label="Take a receipt photo"
        />
        <input
          ref={uploadInput}
          className={styles.hiddenInput}
          type="file"
          accept={acceptedFiles.join(",")}
          onChange={(event) => receiveFile(event, "upload")}
          tabIndex={-1}
          aria-label="Upload a receipt image or PDF"
        />

        <div className={styles.optionGrid}>
          {options.map((option) => (
            <button
              key={option.id}
              type="button"
              className={`${styles.option} ${method === option.id ? styles.selected : ""}`}
              onClick={() => chooseMethod(option.id)}
              disabled={uploading}
              aria-pressed={method === option.id}
            >
              <span className={styles.optionIcon} aria-hidden="true">
                {option.icon}
              </span>
              <span className={styles.optionCopy}>
                <strong>{option.title}</strong>
                <span>{option.description}</span>
              </span>
              <span className={styles.arrow} aria-hidden="true">
                →
              </span>
            </button>
          ))}
        </div>

        {method === "upload" && !stored && (
          <section
            className={`${styles.dropZone} ${dragging ? styles.dragging : ""}`}
            aria-label="Receipt file drop area"
            onDragEnter={enterDropZone}
            onDragLeave={leaveDropZone}
            onDragOver={(event) => {
              if (!event.dataTransfer.types.includes("Files")) return;
              event.preventDefault();
              event.dataTransfer.dropEffect = "copy";
            }}
            onDrop={dropFile}
          >
            <p>Drag and drop your receipt here</p>
            <button
              type="button"
              className={styles.browseButton}
              onClick={() => uploadInput.current?.click()}
              disabled={uploading}
            >
              {file ? "Choose a different file" : "Choose a file"}
            </button>
            <small>JPG, PNG, HEIC, HEIF, WebP, or PDF · up to {maxReceiptMegabytes} MB</small>
          </section>
        )}

        {(method === "camera" || method === "upload") && (
          <div aria-live="polite">
            {fileError && <p className={styles.fileError}>{fileError}</p>}
            {file && (
              <section className={styles.inputPanel} aria-label="Selected receipt">
                <div className={styles.fileRow}>
                  <span className={styles.fileIcon} aria-hidden="true">
                    {file.type === "application/pdf" || /\.pdf$/i.test(file.name) ? "PDF" : "IMG"}
                  </span>
                  <span>
                    <strong>{file.name}</strong>
                    <small>{formatFileSize(file.size)}</small>
                  </span>
                  {selected?.objectKey ? (
                    <ReceiptDelete
                      receiptId={selected.id}
                      objectKey={selected.objectKey}
                      onDeleted={(id) => {
                        setAttachment((current) => current?.id === id ? null : current);
                        if (activeAttachment.current === id) {
                          activeAttachment.current = null;
                          onStepChange(1);
                        }
                      }}
                    />
                  ) : (
                    <button
                      type="button"
                      className={styles.replaceButton}
                      disabled={uploading}
                      onClick={() => {
                        activeAttachment.current = null;
                        setAttachment(null);
                        setConfirmed(false);
                      }}
                    >
                      Remove
                    </button>
                  )}
                </div>
              </section>
            )}
          </div>
        )}

        {method === "paste" && (
          <section className={styles.inputPanel}>
            <label className={styles.field}>
              <span>Receipt text</span>
              <textarea
                autoFocus
                rows={9}
                placeholder={"Nobu Downtown\n2 × Yellowtail Jalapeño   $56.00\n...\nTotal   $245.60"}
                value={receiptText}
                onChange={(event) => {
                  setReceiptText(event.target.value);
                  setConfirmed(false);
                }}
              />
            </label>
            <p className={styles.helper}>{receiptText.trim().length} characters</p>
          </section>
        )}

        {method === "manual" && !manualReviewId && (
          <section className={styles.inputPanel}>
            <div className={styles.manualGrid}>
              <label className={styles.field}>
                <span>Merchant or expense name</span>
                <input
                  autoFocus
                  placeholder="Nobu Downtown"
                  value={merchant}
                    maxLength={200}
                  onChange={(event) => {
                    setMerchant(event.target.value);
                    setConfirmed(false);
                      setManualReviewId(null);
                      onStepChange(1);
                  }}
                />
              </label>
              <label className={styles.field}>
                <span>Receipt total</span>
                <div className={styles.moneyField}>
                  <span>$</span>
                  <input
                    inputMode="decimal"
                    placeholder="0.00"
                    value={total}
                      maxLength={32}
                    onChange={(event) => {
                      setTotal(event.target.value);
                      setConfirmed(false);
                        setManualReviewId(null);
                        onStepChange(1);
                    }}
                  />
                </div>
              </label>
            </div>
            <p className={styles.helper}>
              Line items, tax, tip and fees will be entered during receipt review.
            </p>
          </section>
        )}

        {method && !manualReviewId && (
          <footer className={styles.actions}>
            <span aria-live="polite">
              {uploading && "Uploading receipt…"}
              {stored && "Receipt saved."}
              {!uploading && !stored && (
                ready
                  ? "Receipt input is ready to confirm."
                  : "Complete the selected input to continue."
              )}
            </span>
            <button
              type="submit"
              disabled={!ready || uploading || stored || confirmed}
            >
              {file && fileError ? "Retry upload" : "Confirm receipt input"}
            </button>
          </footer>
        )}

        {confirmed && (
          <div className={styles.success} role="status">
            <span aria-hidden="true">✓</span>
            <div>
              <strong>Step 1 complete</strong>
              <p>Your receipt input is confirmed for this session.</p>
            </div>
          </div>
        )}
      </form>
      {selected?.objectKey && (
        <ReceiptAnalysis
          key={selected.id}
          receiptId={selected.id}
          objectKey={selected.objectKey}
          step={step}
          onStepChange={onStepChange}
        />
      )}
      {method === "manual" && manualReviewId && (
        <ReceiptReview
          key={manualReviewId}
          receiptId={manualReviewId}
          manual={{ merchant: merchant.trim(), total: total.trim() }}
          step={step}
          onStepChange={onStepChange}
        />
      )}
    </div>
  );
}
