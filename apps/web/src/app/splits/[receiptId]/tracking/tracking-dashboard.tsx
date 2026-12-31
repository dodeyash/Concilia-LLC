"use client";

import { useEffect, useState } from "react";

import layout from "../../invitation.module.css";
import styles from "../../new/split-configuration.module.css";
import ReceiptTotals from "../../receipt-totals";
import { smsLabels } from "../../sms-status";
import { hostKeyStorage, money, splitModeLabels, type ConfirmedReceipt, type ReceiptItem, type SplitMode } from "../../split-display";
import dashboardStyles from "./tracking.module.css";

const statuses = { ready: "Link ready", opened: "Link opened", choices_saved: "Choices saved" };

type Guest = {
  number: string;
  display: string;
  status: keyof typeof statuses;
  sms_status: string | null;
  assigned_items: ReceiptItem[];
  claimed_items: ReceiptItem[];
  share_minor: number;
  received_minor: number;
  outstanding_minor: number;
};

type Tracking = {
  receipt: ConfirmedReceipt;
  mode: SplitMode;
  guests: Guest[];
  host_share_minor: number | null;
  received_minor: number;
  outstanding_minor: number;
  open_items: ReceiptItem[];
  pending_adjustments_minor: number;
  pending_adjustment_count: number;
  shares_can_change: boolean;
  links_expired: boolean;
};

type Repayment = {
  number: string;
  action: "record" | "clear";
  expected_share_minor: number;
  expected_received_minor: number;
};

async function loadTracking(
  receiptId: string,
  repayment?: Repayment,
  signal?: AbortSignal,
): Promise<Tracking> {
  const hostKey = localStorage.getItem(hostKeyStorage(receiptId));
  if (!hostKey) throw new Error("Open tracking from the browser where you created the invitation links.");
  const response = await fetch(`/api/receipts/${receiptId}/tracking`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ request_key: hostKey, repayment }),
    signal,
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || !payload) {
    throw new Error(typeof payload?.detail === "string" ? payload.detail : "Could not load split tracking.");
  }
  return payload;
}

export default function TrackingDashboard({ receiptId }: { receiptId: string }) {
  const [tracking, setTracking] = useState<Tracking | null>(null);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    loadTracking(receiptId, undefined, controller.signal).then((data) => {
      if (!controller.signal.aborted) setTracking(data);
    }).catch((failure: Error) => {
      if (!controller.signal.aborted) setError(failure.message);
    });
    return () => controller.abort();
  }, [receiptId]);

  async function update(repayment?: Repayment) {
    if (pending) return;
    setPending(true);
    setError("");
    setNotice("");
    try {
      setTracking(await loadTracking(receiptId, repayment));
      setNotice(repayment
        ? repayment.action === "record" ? "Repayment recorded." : "Recorded repayment cleared."
        : "Tracking updated.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not update split tracking.");
    } finally {
      setPending(false);
    }
  }

  function updatePayment(guest: Guest, action: Repayment["action"]) {
    void update({
      number: guest.number,
      action,
      expected_share_minor: guest.share_minor,
      expected_received_minor: guest.received_minor,
    });
  }

  return (
    <section className={styles.panel} aria-labelledby="tracking-title">
      <header className={styles.header}>
        <h1 id="tracking-title">{tracking ? `Tracking ${tracking.receipt.merchant}` : "Split tracking"}</h1>
        {tracking && <p>{splitModeLabels[tracking.mode]} · {tracking.guests.length} {tracking.guests.length === 1 ? "guest" : "guests"}</p>}
      </header>
      <div className={layout.controls}>
        <button className={styles.secondary} type="button" disabled={pending || (!tracking && !error)} onClick={() => update()}>
          {pending ? "Updating…" : "Refresh tracking"}
        </button>
      </div>
      {error && <p className={styles.error} role="alert">{error}</p>}
      <p className={styles.help} role="status">{!tracking && !error ? "Loading tracking…" : notice}</p>
      {tracking && (
        <>
          <div className={dashboardStyles.summary}>
            <div className={styles.preview}>
              <h3>Receipt breakdown</h3>
              <ReceiptTotals total={tracking.receipt.total_minor} adjustments={tracking.receipt.adjustments} />
            </div>
            <div className={styles.preview}>
              <h3>Repayments</h3>
              <dl>
                {tracking.host_share_minor !== null && (
                  <div><dt>Your share</dt><dd>{money(tracking.host_share_minor)}</dd></div>
                )}
                <div><dt>Recorded as received</dt><dd>{money(tracking.received_minor)}</dd></div>
                <div className={styles.total}><dt>Outstanding from guests</dt><dd>{money(tracking.outstanding_minor)}</dd></div>
              </dl>
              {tracking.shares_can_change && <p className={styles.help}>Guest shares can change as people update their choices.</p>}
            </div>
          </div>

          {(tracking.open_items.length > 0 || tracking.pending_adjustment_count > 0) && (
            <div className={styles.preview}>
              <h3>Awaiting item claims</h3>
              <dl>
                {tracking.open_items.map((item) => (
                  <div key={item.id}><dt>{item.description}</dt><dd>{money(item.amount_minor)}</dd></div>
                ))}
                {tracking.pending_adjustment_count > 0 && (
                  <div><dt>Adjustments awaiting claims</dt><dd>{money(tracking.pending_adjustments_minor)}</dd></div>
                )}
              </dl>
            </div>
          )}

          <section className={styles.section} aria-labelledby="tracking-guests">
            <h3 id="tracking-guests">Guest activity</h3>
            {tracking.links_expired && <p className={styles.help}>The guest links have expired.</p>}
            <p className={styles.help}>Record each repayment here after you receive it.</p>
            <ul className={layout.cards}>
              {tracking.guests.map((guest) => (
                <li className={layout.card} key={guest.number}>
                  <div className={dashboardStyles.guestHeading}>
                    <strong>{guest.display}</strong>
                    <span>{statuses[guest.status]}</span>
                  </div>
                  {guest.sms_status && smsLabels[guest.sms_status] && (
                    <p className={styles.help}>{smsLabels[guest.sms_status]}</p>
                  )}
                  {guest.assigned_items.length > 0 && (
                    <p className={styles.help}>Assigned items · {guest.assigned_items.map((item) => item.description).join(", ")}</p>
                  )}
                  {guest.claimed_items.length > 0 && (
                    <p className={styles.help}>Claimed items · {guest.claimed_items.map((item) => item.description).join(", ")}</p>
                  )}
                  <div className={styles.preview}>
                    <dl>
                      <div><dt>{tracking.shares_can_change ? "Estimated share" : "Share"}</dt><dd>{money(guest.share_minor)}</dd></div>
                      <div><dt>Received</dt><dd>{money(guest.received_minor)}</dd></div>
                      <div className={styles.total}><dt>Outstanding</dt><dd>{money(guest.outstanding_minor)}</dd></div>
                      {guest.received_minor > Math.max(0, guest.share_minor) && (
                        <div><dt>Received above current share</dt><dd>{money(guest.received_minor - Math.max(0, guest.share_minor))}</dd></div>
                      )}
                    </dl>
                  </div>
                  <div className={layout.controls}>
                    {guest.outstanding_minor > 0 && (
                      <button type="button" className={styles.primary} disabled={pending} onClick={() => updatePayment(guest, "record")}>
                        Record {money(guest.outstanding_minor)} received
                      </button>
                    )}
                    {guest.received_minor > 0 && (
                      <button type="button" className={styles.secondary} disabled={pending} onClick={() => updatePayment(guest, "clear")}>
                        Clear recorded payment
                      </button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </section>
  );
}
