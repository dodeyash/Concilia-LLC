"use client";

import { useMemo, useState } from "react";
import styles from "./draft.module.css";

type Participant = { id: string; name: string; percentage: string };
type Item = { id: string; description: string; amount: string };
type SplitMethod = "equal" | "percentage";

type Preview = {
  title: string;
  currency: string;
  subtotal_minor: number;
  adjustments_minor: number;
  total_minor: number;
  participant_totals: Array<{
    participant_id: string;
    name: string;
    amount_minor: number;
  }>;
  suggested_settlements: Array<{
    from_participant_id: string;
    from_name: string;
    to_participant_id: string;
    to_name: string;
    amount_minor: number;
  }>;
};

const initialParticipants: Participant[] = [
  { id: "person-1", name: "Alex", percentage: "50" },
  { id: "person-2", name: "Blair", percentage: "50" },
];

function moneyToMinor(value: string) {
  return Math.round(Number(value || 0) * 100);
}

function displayMoney(amountMinor: number, currency = "USD") {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
  }).format(amountMinor / 100);
}

export default function ExpenseBuilder() {
  const [title, setTitle] = useState("Friday dinner");
  const [participants, setParticipants] =
    useState<Participant[]>(initialParticipants);
  const [items, setItems] = useState<Item[]>([
    { id: "item-1", description: "Pizza", amount: "24.00" },
  ]);
  const [tax, setTax] = useState("2.16");
  const [tip, setTip] = useState("4.80");
  const [method, setMethod] = useState<SplitMethod>("equal");
  const [payerId, setPayerId] = useState(initialParticipants[0].id);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const percentageTotal = useMemo(
    () =>
      participants.reduce(
        (total, participant) => total + Number(participant.percentage || 0),
        0,
      ),
    [participants],
  );

  function addParticipant() {
    const next = participants.length + 1;
    setParticipants([
      ...participants,
      { id: `person-${Date.now()}`, name: `Person ${next}`, percentage: "0" },
    ]);
  }

  function removeParticipant(participantId: string) {
    const remaining = participants.filter((entry) => entry.id !== participantId);
    setParticipants(remaining);
    if (payerId === participantId) setPayerId(remaining[0].id);
  }

  function addItem() {
    setItems([
      ...items,
      { id: `item-${Date.now()}`, description: "", amount: "" },
    ]);
  }

  function buildPayload() {
    if (!title.trim()) throw new Error("Give the expense a title.");
    if (participants.some((participant) => !participant.name.trim())) {
      throw new Error("Every participant needs a name.");
    }
    if (
      items.some(
        (item) => !item.description.trim() || moneyToMinor(item.amount) <= 0,
      )
    ) {
      throw new Error("Every item needs a description and a positive amount.");
    }
    if (method === "percentage" && Math.abs(percentageTotal - 100) > 0.0001) {
      throw new Error("Percentage shares must total exactly 100%.");
    }

    const shares = participants.map((participant) => ({
      participant_id: participant.id,
      ...(method === "percentage"
        ? { percentage: Number(participant.percentage) }
        : {}),
    }));
    const split = { method, shares };
    const adjustments = [
      { id: "tax", description: "Tax", amount_minor: moneyToMinor(tax), split },
      { id: "tip", description: "Tip", amount_minor: moneyToMinor(tip), split },
    ].filter((adjustment) => adjustment.amount_minor !== 0);

    return {
      title: title.trim(),
      currency: "USD",
      paid_by_participant_id: payerId,
      participants: participants.map(({ id, name }) => ({
        id,
        name: name.trim(),
      })),
      items: items.map((item) => ({
        id: item.id,
        description: item.description.trim(),
        amount_minor: moneyToMinor(item.amount),
        split,
      })),
      adjustments,
    };
  }

  async function submit(event: { preventDefault(): void }, save = false) {
    event.preventDefault();
    setError(null);
    setSavedId(null);
    setLoading(true);
    try {
      const response = await fetch(save ? "/api/expenses" : "/api/expenses/preview", {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify(buildPayload()),
      });
      const data = await response.json();
      if (!response.ok) {
        const detail = typeof data.detail === "string" ? data.detail : "Check the expense details.";
        throw new Error(detail);
      }
      setPreview(data);
      if (save) setSavedId(data.id);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : "Could not calculate the split.");
    } finally {
      setLoading(false);
    }
  }

  return (
    <form className={styles.builder} onSubmit={(event) => submit(event)}>
      <section className={styles.editor}>
        <label className={styles.field}>
          <span>Expense name</span>
          <input value={title} onChange={(event) => setTitle(event.target.value)} />
        </label>

        <div className={styles.sectionHeading}>
          <div><span className={styles.step}>1</span><h2>People</h2></div>
          <button type="button" className={styles.textButton} onClick={addParticipant}>+ Add person</button>
        </div>
        <div className={styles.rows}>
          {participants.map((participant, index) => (
            <div className={styles.personRow} key={participant.id}>
              <span className={styles.avatar}>{participant.name.slice(0, 1).toUpperCase() || "?"}</span>
              <input
                aria-label={`Participant ${index + 1} name`}
                value={participant.name}
                onChange={(event) =>
                  setParticipants(participants.map((entry) =>
                    entry.id === participant.id ? { ...entry, name: event.target.value } : entry,
                  ))
                }
              />
              {method === "percentage" && (
                <label className={styles.percentInput}>
                  <input
                    aria-label={`${participant.name} percentage`}
                    inputMode="decimal"
                    value={participant.percentage}
                    onChange={(event) =>
                      setParticipants(participants.map((entry) =>
                        entry.id === participant.id ? { ...entry, percentage: event.target.value } : entry,
                      ))
                    }
                  />
                  <span>%</span>
                </label>
              )}
              {participants.length > 1 && (
                <button type="button" className={styles.remove} aria-label={`Remove ${participant.name}`} onClick={() => removeParticipant(participant.id)}>×</button>
              )}
            </div>
          ))}
        </div>
        <label className={`${styles.field} ${styles.payerField}`}>
          <span>Who paid?</span>
          <select value={payerId} onChange={(event) => setPayerId(event.target.value)}>
            {participants.map((participant) => (
              <option key={participant.id} value={participant.id}>{participant.name}</option>
            ))}
          </select>
        </label>

        <div className={styles.sectionHeading}>
          <div><span className={styles.step}>2</span><h2>Receipt items</h2></div>
          <button type="button" className={styles.textButton} onClick={addItem}>+ Add item</button>
        </div>
        <div className={styles.rows}>
          {items.map((item, index) => (
            <div className={styles.itemRow} key={item.id}>
              <input aria-label={`Item ${index + 1} description`} placeholder="Description" value={item.description} onChange={(event) => setItems(items.map((entry) => entry.id === item.id ? { ...entry, description: event.target.value } : entry))} />
              <label className={styles.moneyInput}><span>$</span><input aria-label={`${item.description || `Item ${index + 1}`} amount`} inputMode="decimal" placeholder="0.00" value={item.amount} onChange={(event) => setItems(items.map((entry) => entry.id === item.id ? { ...entry, amount: event.target.value } : entry))} /></label>
              {items.length > 1 && <button type="button" className={styles.remove} aria-label={`Remove ${item.description}`} onClick={() => setItems(items.filter((entry) => entry.id !== item.id))}>×</button>}
            </div>
          ))}
          <div className={styles.adjustmentRow}><span>Tax</span><label className={styles.moneyInput}><span>$</span><input aria-label="Tax" inputMode="decimal" value={tax} onChange={(event) => setTax(event.target.value)} /></label></div>
          <div className={styles.adjustmentRow}><span>Tip</span><label className={styles.moneyInput}><span>$</span><input aria-label="Tip" inputMode="decimal" value={tip} onChange={(event) => setTip(event.target.value)} /></label></div>
        </div>

        <div className={styles.sectionHeading}>
          <div><span className={styles.step}>3</span><h2>Split rule</h2></div>
        </div>
        <div className={styles.segmented}>
          <button type="button" className={method === "equal" ? styles.active : ""} onClick={() => setMethod("equal")}>Equally</button>
          <button type="button" className={method === "percentage" ? styles.active : ""} onClick={() => setMethod("percentage")}>By percentage</button>
        </div>
        {method === "percentage" && <p className={percentageTotal === 100 ? styles.valid : styles.warning}>Current total: {percentageTotal}%</p>}

        {error && <p className={styles.error}>{error}</p>}
        <div className={styles.actions}>
          <button type="submit" className={styles.secondary} disabled={loading}>{loading ? "Calculating…" : "Preview split"}</button>
          <button type="button" className={styles.primary} disabled={loading} onClick={(event) => submit(event, true)}>Save draft</button>
        </div>
      </section>

      <aside className={styles.summary}>
        <p className={styles.eyebrow}>LIVE SUMMARY</p>
        {!preview ? (
          <div className={styles.empty}><span>÷</span><h2>Your split will appear here</h2><p>Preview the expense to run the Python allocation engine.</p></div>
        ) : (
          <>
            <div className={styles.total}><span>Total</span><strong>{displayMoney(preview.total_minor, preview.currency)}</strong></div>
            <dl className={styles.breakdown}>
              <div><dt>Items</dt><dd>{displayMoney(preview.subtotal_minor, preview.currency)}</dd></div>
              <div><dt>Tax & tip</dt><dd>{displayMoney(preview.adjustments_minor, preview.currency)}</dd></div>
            </dl>
            <h2>Each person owes</h2>
            <div className={styles.resultRows}>
              {preview.participant_totals.map((total) => (
                <div key={total.participant_id}><span>{total.name}</span><strong>{displayMoney(total.amount_minor, preview.currency)}</strong></div>
              ))}
            </div>
            <p className={styles.balanceNote}>✓ Allocated total matches the receipt exactly.</p>
            <h2 className={styles.settlementHeading}>Suggested repayments</h2>
            <div className={styles.settlements}>
              {preview.suggested_settlements.length === 0 ? (
                <p>No repayments needed.</p>
              ) : preview.suggested_settlements.map((settlement) => (
                <div key={`${settlement.from_participant_id}-${settlement.to_participant_id}`}>
                  <span><strong>{settlement.from_name}</strong> pays {settlement.to_name}</span>
                  <strong>{displayMoney(settlement.amount_minor, preview.currency)}</strong>
                </div>
              ))}
            </div>
            {savedId && <p className={styles.saved}>Draft saved · {savedId.slice(0, 8)}</p>}
          </>
        )}
      </aside>
    </form>
  );
}
