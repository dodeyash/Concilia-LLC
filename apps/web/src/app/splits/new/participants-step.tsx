"use client";

import { type FormEvent, useRef, useState } from "react";

import { smsLabels } from "../sms-status";
import styles from "./participants-step.module.css";

type Guest = { number: string; display: string; smsStatus?: string };
export type ParticipantSnapshot = { guests: Guest[]; include_host: boolean; requestKey: string | null };

export default function ParticipantsStep({
  receiptId,
  onBack,
  onContinue,
}: {
  receiptId: string;
  onBack: () => void;
  onContinue: (selection: ParticipantSnapshot) => void;
}) {
  const input = useRef<HTMLInputElement>(null);
  const requestKey = useRef<string | null>(null);
  const [guests, setGuests] = useState<Guest[]>([]);
  const [includeHost, setIncludeHost] = useState(true);
  const [phone, setPhone] = useState("");
  const [pending, setPending] = useState<"add" | "remove" | "confirm" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirmed, setConfirmed] = useState(false);
  const count = guests.length + Number(includeHost);

  async function update(
    selection: string[],
    confirm: boolean,
    sms?: { action: "add" | "remove"; phone_number: string },
  ) {
    if (pending) return;
    setPending(confirm ? "confirm" : sms?.action ?? "add");
    setError(null);
    try {
      if (sms) {
        requestKey.current ??= Array.from(
          crypto.getRandomValues(new Uint8Array(32)),
          (byte) => byte.toString(16).padStart(2, "0"),
        ).join("");
      }
      const response = await fetch(`/api/receipts/${receiptId}/participants`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          phone_numbers: selection,
          include_host: includeHost,
          confirm,
          sms: sms && { ...sms, request_key: requestKey.current },
        }),
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok || payload?.receipt_id !== receiptId || !Array.isArray(payload?.guests)) {
        setError(typeof payload?.detail === "string" ? payload.detail : "Could not check the participants.");
        return;
      }
      const addedNumber = sms?.action === "add" ? payload.guests.at(-1)?.number : null;
      setGuests(payload.guests.map((guest: Guest) => ({
        ...guest,
        smsStatus: guest.number === addedNumber
          ? payload.sms_status
          : guests.find((previous) => previous.number === guest.number)?.smsStatus,
      })));
      setConfirmed(payload.confirmed === true);
      if (sms?.action !== "remove") setPhone("");
    } catch {
      setError("Could not reach the receipt API. Try again.");
    } finally {
      setPending(null);
    }
  }

  function addGuest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!phone.trim()) return;
    void update([...guests.map((guest) => guest.number), phone.trim()], false, {
      action: "add",
      phone_number: phone.trim(),
    });
  }

  function removeGuest(guest: Guest) {
    const remaining = guests.filter((entry) => entry.number !== guest.number);
    if (guest.smsStatus && guest.smsStatus !== "manual" && guest.smsStatus !== "not_approved") {
      void update(remaining.map(({ number }) => number), false, {
        action: "remove",
        phone_number: guest.number,
      });
      return;
    }
    setGuests(remaining);
    setConfirmed(false);
    setError(null);
  }

  function confirmParticipants() {
    if (phone.trim()) {
      setError("Add or clear the number in the phone field before confirming.");
      input.current?.focus();
      return;
    }
    void update(guests.map((guest) => guest.number), true);
  }

  return (
    <section className={styles.panel} aria-labelledby="participants-title">
      <h2 id="participants-title">Who’s splitting this receipt?</h2>
      <form onSubmit={addGuest}>
        <label htmlFor="participant-phone" className={styles.label}>Guest phone number</label>
        <div className={styles.phoneRow}>
          <input
            ref={input}
            id="participant-phone"
            type="tel"
            autoComplete="off"
            placeholder="(202) 555-0142"
            aria-describedby="participant-phone-hint"
            aria-invalid={error ? true : undefined}
            maxLength={40}
            value={phone}
            onChange={(event) => {
              setPhone(event.target.value);
              setError(null);
            }}
            disabled={pending !== null}
          />
          <button type="submit" disabled={pending !== null || !phone.trim()}>
            {pending === "add" ? "Adding…" : "Add guest"}
          </button>
        </div>
        <p id="participant-phone-hint" className={styles.help}>
          US numbers can omit +1. For international numbers, include the country code, such as +44.
        </p>
        <p className={styles.help}>Adding a guest can send an invitation text. Add only guests who agreed to receive one.</p>
      </form>

      <label className={styles.host}>
        <input
          type="checkbox"
          checked={includeHost}
          disabled={pending !== null}
          onChange={(event) => {
            setIncludeHost(event.target.checked);
            setConfirmed(false);
            setError(null);
          }}
        />
        Include me in the split
      </label>

      <div className={styles.selection}>
        <p aria-live="polite">{count} {count === 1 ? "participant" : "participants"} selected</p>
        {(includeHost || guests.length > 0) && (
          <ul className={styles.tags} aria-label="Selected participants">
            {includeHost && <li className={styles.hostTag}>You (host)</li>}
            {guests.map((guest) => (
              <li key={guest.number}>
                <span>{guest.display}</span>
                {guest.smsStatus && smsLabels[guest.smsStatus] && (
                  <small role="status">{smsLabels[guest.smsStatus]}</small>
                )}
                <button
                  type="button"
                  disabled={pending !== null}
                  aria-label={`Remove ${guest.display}`}
                  onClick={() => removeGuest(guest)}
                >
                  ×
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {error && <p className={styles.error} role="alert">{error}</p>}
      {confirmed && <p className={styles.confirmed} role="status">Participants confirmed.</p>}
      <div className={styles.actions}>
        <button type="button" className={styles.back} disabled={pending !== null} onClick={onBack}>
          Back to receipt review
        </button>
        {confirmed ? (
          <button type="button" disabled={pending !== null} onClick={() => {
            if (phone.trim()) {
              setError("Add or clear the number in the phone field before continuing.");
              input.current?.focus();
              return;
            }
            onContinue({ guests, include_host: includeHost, requestKey: requestKey.current });
          }}>
            Continue to split mode
          </button>
        ) : (
          <button
            type="button"
            disabled={!guests.length || pending !== null}
            onClick={confirmParticipants}
          >
            {pending === "confirm" ? "Confirming…" : "Confirm participants"}
          </button>
        )}
      </div>
    </section>
  );
}
