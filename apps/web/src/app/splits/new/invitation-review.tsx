"use client";

import { type MouseEvent, useRef, useState } from "react";

import { hostKeyStorage, money, splitModeLabels } from "../split-display";
import invitationStyles from "../invitation.module.css";
import ReceiptTotals from "../receipt-totals";
import type { ParticipantSnapshot } from "./participants-step";
import type { SplitRequest } from "./split-configuration";
import styles from "./split-configuration.module.css";

type Invitation = { number: string; display: string; token: string };

export default function InvitationReview({
  receiptId,
  configuration,
  participants,
  openItemCount,
  onBack,
}: {
  receiptId: string;
  configuration: SplitRequest;
  participants: ParticipantSnapshot;
  openItemCount: number;
  onBack: () => void;
}) {
  const requestKey = useRef(participants.requestKey);
  const messageFields = useRef(new Map<string, HTMLTextAreaElement>());
  const [invites, setInvites] = useState<Invitation[]>([]);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [origin, setOrigin] = useState("");
  const { receipt, mode } = configuration;
  const hasAutomaticMessages = participants.guests.some(({ smsStatus }) =>
    smsStatus && ["pending", "queued", "sending", "submitted", "unknown"].includes(smsStatus),
  );
  const prompt = openItemCount
    ? "Select the items you shared and review your share here."
    : "Review your items and your share here.";
  const preview = `Hey! You’ve been invited to split a ${money(receipt.total_minor)} bill at ${receipt.merchant}. ${prompt}`;

  async function prepareLinks() {
    if (pending || invites.length) return;
    setPending(true);
    setError("");
    try {
      requestKey.current ??= Array.from(
        crypto.getRandomValues(new Uint8Array(32)),
        (byte) => byte.toString(16).padStart(2, "0"),
      ).join("");
      const response = await fetch(`/api/receipts/${receiptId}/invitations`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ request_key: requestKey.current, configuration }),
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok || !Array.isArray(payload?.invites)) {
        setError(typeof payload?.detail === "string" ? payload.detail : "Could not create the links. Try again.");
        return;
      }
      setOrigin(window.location.origin);
      setInvites(payload.invites);
      setNotice("Invitation links are ready to copy.");
    } catch {
      setError("Could not create the links. Check that the Python API is running and try again.");
    } finally {
      setPending(false);
    }
  }

  async function copy(text: string, invite: Invitation, kind: "Link" | "Text message") {
    try {
      await navigator.clipboard.writeText(text);
      setNotice(`${kind} copied for ${invite.display}.`);
    } catch {
      const field = messageFields.current.get(invite.number);
      field?.focus();
      if (kind === "Link") {
        field?.setSelectionRange(field.value.length - text.length, field.value.length);
      } else {
        field?.select();
      }
      setNotice(`${kind} selected. Use your device’s copy command.`);
    }
  }

  function openTracking(event: MouseEvent<HTMLAnchorElement>) {
    try {
      if (!requestKey.current) throw new Error("Missing host key");
      localStorage.setItem(hostKeyStorage(receiptId), requestKey.current);
    } catch {
      event.preventDefault();
      setError("Could not open tracking. Allow local storage in this browser and try again.");
    }
  }

  return (
    <section className={styles.panel} aria-labelledby="invitation-review-title">
      <header className={styles.header}>
        <h2 id="invitation-review-title">Review and send invitations</h2>
        <p>{hasAutomaticMessages
          ? "Activate the links so invited guests can open the split. You can also copy a link to share it manually."
          : "Copy each guest’s message and send it from your messaging app."}</p>
      </header>

      <div className={styles.preview}>
        <h3>{receipt.merchant}</h3>
        <p className={styles.help}>{splitModeLabels[mode]} · {receipt.items.length} receipt items</p>
        <ReceiptTotals total={receipt.total_minor} adjustments={receipt.adjustments} />
        <p className={invitationStyles.recipients}>
          <strong>Participants</strong>
          <span>{[
            ...(participants.include_host ? ["You (host)"] : []),
            ...participants.guests.map(({ display }) => display),
          ].join(", ")}</span>
        </p>
      </div>

      <p className={styles.help}>
        {origin && /^https?:\/\/(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/.test(origin)
          && "Local links open on this computer. "}
        Invitation links expire after 30 days.
      </p>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <p className={styles.help} role="status">{notice}</p>

      {invites.length === 0 ? (
        <>
          <div className={styles.preview}>
            <h3>Text message preview</h3>
            <p>{preview}</p>
            <p className={styles.help}>[Personalized link]</p>
          </div>
          <div className={styles.actions}>
            <button type="button" className={styles.secondary} disabled={pending} onClick={onBack}>
              Back to split mode
            </button>
            <button type="button" className={styles.primary} disabled={pending} onClick={prepareLinks}>
              {pending ? "Preparing links…" : hasAutomaticMessages ? "Activate invitation links" : "Create invitation links"}
            </button>
          </div>
        </>
      ) : (
        <>
          <ul className={invitationStyles.cards} aria-label="Guest invitations">
            {invites.map((invite) => {
              const link = `${origin}/invite#${invite.token}`;
              const message = `${preview}\n\n${link}`;
              return (
                <li key={invite.number} className={invitationStyles.card}>
                  <label className={invitationStyles.message}>
                    <strong>Text message for {invite.display}</strong>
                    <textarea
                      ref={(node) => {
                        if (node) messageFields.current.set(invite.number, node);
                        else messageFields.current.delete(invite.number);
                      }}
                      value={message}
                      readOnly
                      rows={5}
                      spellCheck={false}
                    />
                  </label>
                  <div className={invitationStyles.controls}>
                    <button type="button" className={styles.primary} onClick={() => copy(message, invite, "Text message")}>
                      Copy text message
                    </button>
                    <button type="button" className={styles.secondary} onClick={() => copy(link, invite, "Link")}>
                      Copy link
                    </button>
                    <a className={invitationStyles.link} href={link} target="_blank" rel="noopener noreferrer">
                      Open guest view
                    </a>
                  </div>
                </li>
              );
            })}
          </ul>
          <div className={styles.actions}>
            <a
              href={`/splits/${receiptId}/tracking`}
              className={`${styles.primary} ${invitationStyles.trackLink}`}
              onClick={openTracking}
            >
              Finish and track split
            </a>
          </div>
        </>
      )}
    </section>
  );
}
