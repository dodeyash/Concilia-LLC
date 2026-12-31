"use client";

import { useEffect, useState, useSyncExternalStore } from "react";

import invitationStyles from "../splits/invitation.module.css";
import styles from "../splits/new/split-configuration.module.css";
import {
  money,
  splitModeLabels,
  type AdjustmentAmount,
  type AdjustmentMethod,
  type ReceiptItem,
  type SplitMode,
} from "../splits/split-display";

const adjustmentLabels = { tax: "Tax", tip: "Tip", fee: "Fee", discount: "Discount" };
const percent = new Intl.NumberFormat("en-US", { style: "percent", maximumFractionDigits: 1 });

type GuestSplit = {
  merchant: string;
  mode: SplitMode;
  claimable_items: ReceiptItem[];
  claimed_item_ids: string[];
  share_minor: number;
  received_minor: number;
  breakdown: {
    items: ReceiptItem[];
    subtotal_minor: number;
    receipt_subtotal_minor: number;
    adjustments: (AdjustmentAmount & {
      id: string;
      method: AdjustmentMethod;
    })[];
  };
  estimated: boolean;
};

type GuestInvitationResult = GuestSplit | { state: "pending" };

function subscribeToLink(change: () => void) {
  window.addEventListener("hashchange", change);
  return () => window.removeEventListener("hashchange", change);
}

async function fetchGuestSplit(
  body: { token: string; item_ids?: string[] },
  signal?: AbortSignal,
): Promise<GuestInvitationResult> {
  const response = await fetch("/api/receipts/invitations/guest", {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  const payload = await response.json().catch(() => null);
  if (!response.ok || !payload) {
    throw new Error(typeof payload?.detail === "string" ? payload.detail : "Could not open this invitation.");
  }
  return payload;
}

export default function GuestInvitation() {
  const token = useSyncExternalStore(
    subscribeToLink,
    () => window.location.hash.slice(1),
    () => null,
  );
  return (
    <section className={styles.panel} aria-labelledby="guest-invitation-title">
      {token && /^[A-Za-z0-9_-]{43}$/.test(token) ? (
        <GuestSplitDetails key={token} token={token} />
      ) : (
        <header className={styles.header}>
          <h2 id="guest-invitation-title">Split invitation</h2>
          <p role="status">{token === null ? "Opening invitation…" : "Open the full invitation link from your text message."}</p>
        </header>
      )}
    </section>
  );
}

function GuestSplitDetails({ token }: { token: string }) {
  const [split, setSplit] = useState<GuestSplit | null>(null);
  const [choices, setChoices] = useState<string[]>([]);
  const [saving, setSaving] = useState(false);
  const [awaitingHost, setAwaitingHost] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    let retry: ReturnType<typeof setTimeout> | undefined;

    async function loadInvitation() {
      try {
        const result = await fetchGuestSplit({ token }, controller.signal);
        if (controller.signal.aborted) return;
        if ("state" in result) {
          setAwaitingHost(true);
          retry = setTimeout(loadInvitation, 5_000);
        } else {
          setAwaitingHost(false);
          setSplit(result);
          setChoices(result.claimed_item_ids);
        }
      } catch (failure) {
        if (!controller.signal.aborted) {
          setAwaitingHost(false);
          setError(failure instanceof Error ? failure.message : "Could not open this invitation.");
        }
      }
    }

    void loadInvitation();
    return () => {
      controller.abort();
      clearTimeout(retry);
    };
  }, [token]);

  async function saveChoices() {
    if (saving) return;
    setSaving(true);
    setNotice("");
    setError("");
    try {
      const result = await fetchGuestSplit({ token, item_ids: choices });
      if ("state" in result) throw new Error("This split is still being prepared.");
      setSplit(result);
      setChoices(result.claimed_item_ids);
      setNotice("Your choices were saved.");
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Could not save your choices.");
    } finally {
      setSaving(false);
    }
  }

  return (
    <>
      <header className={styles.header}>
        <h2 id="guest-invitation-title">{split ? `Split at ${split.merchant}` : "Split invitation"}</h2>
        {split && <p>{splitModeLabels[split.mode]}</p>}
      </header>
      {error && <p className={styles.error} role="alert">{error}</p>}
      {!split && !error && (
        <p role="status">{awaitingHost
          ? "The host is still preparing this split. This page will update when it’s ready."
          : "Opening invitation…"}</p>
      )}
      {split && (
        <>
          {split.claimable_items.length > 0 && (
            <section className={styles.section} aria-labelledby="guest-choices-title">
              <h3 id="guest-choices-title">Choose the dishes you had</h3>
              <p className={styles.help}>Choose shared dishes too. Their price is divided among the people who claim them.</p>
              <fieldset className={styles.group} disabled={saving} aria-labelledby="guest-choices-title">
                <div className={invitationStyles.choices}>
                  {split.claimable_items.map((item) => (
                    <label key={item.id} className={invitationStyles.choice}>
                      <input
                        type="checkbox"
                        checked={choices.includes(item.id)}
                        onChange={(event) => {
                          const checked = event.target.checked;
                          setChoices((current) => checked
                            ? [...current, item.id]
                            : current.filter((id) => id !== item.id));
                          setNotice("");
                        }}
                      />
                      <span>{item.description}</span>
                      <strong>{money(item.amount_minor)}</strong>
                    </label>
                  ))}
                </div>
                <button className={styles.primary} type="button" onClick={saveChoices}>
                  {saving ? "Saving…" : "Save my choices"}
                </button>
              </fieldset>
              <p className={styles.help} role="status">{notice}</p>
            </section>
          )}
          <GuestAmounts
            split={split}
            unsaved={choices.length !== split.claimed_item_ids.length
              || choices.some((id) => !split.claimed_item_ids.includes(id))}
          />
        </>
      )}
    </>
  );
}

function GuestAmounts({ split, unsaved }: { split: GuestSplit; unsaved: boolean }) {
  const { items, subtotal_minor, receipt_subtotal_minor, adjustments } = split.breakdown;
  const itemPercent = receipt_subtotal_minor > 0
    ? percent.format(subtotal_minor / receipt_subtotal_minor)
    : null;
  const amountDue = Math.max(0, split.share_minor - split.received_minor);

  return (
    <section className={styles.preview} aria-labelledby="guest-amount-title">
      <h3 id="guest-amount-title">Your bill breakdown</h3>
      <dl>
        {items.map((item) => (
          <div key={item.id}><dt>{item.description}</dt><dd>{money(item.amount_minor)}</dd></div>
        ))}
        <div className={styles.total}><dt>Your item subtotal</dt><dd>{money(subtotal_minor)}</dd></div>
        {adjustments.map((adjustment) => (
          <div key={adjustment.id}>
            <dt>
              {adjustmentLabels[adjustment.kind]}
              {adjustment.method === "proportional" && itemPercent && (
                <small className={invitationStyles.allocationNote}>Based on your {itemPercent} share of item costs</small>
              )}
              {adjustment.method === "equal" && (
                <small className={invitationStyles.allocationNote}>Split equally</small>
              )}
            </dt>
            <dd>{money(adjustment.amount_minor)}</dd>
          </div>
        ))}
        {split.share_minor !== amountDue && <div><dt>Your share</dt><dd>{money(split.share_minor)}</dd></div>}
        {split.received_minor > 0 && <div><dt>Already received</dt><dd>{money(split.received_minor)}</dd></div>}
        <div className={styles.total}>
          <dt>{split.estimated ? "Estimated amount you owe" : "Amount you owe"}</dt>
          <dd aria-live="polite">{money(amountDue)}</dd>
        </div>
      </dl>
      {unsaved && <p className={styles.help}>Save your choices to update this amount.</p>}
      {split.estimated && <p className={styles.help}>Your amount may change if other guests claim the same dishes.</p>}
    </section>
  );
}
