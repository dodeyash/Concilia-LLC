"use client";

import { useState } from "react";

import { money, splitModeLabels, type AdjustmentMethod, type ConfirmedReceipt, type SplitMode } from "../split-display";
import InvitationReview from "./invitation-review";
import type { ParticipantSnapshot } from "./participants-step";
import styles from "./split-configuration.module.css";

type AdjustmentRule = { method: AdjustmentMethod; participant_id?: string };

export type SplitRequest = {
  receipt: ConfirmedReceipt;
  participants: { phone_numbers: string[]; include_host: boolean };
  mode: SplitMode;
  assignments: Record<string, string[]>;
  adjustment_rules: Record<string, AdjustmentRule>;
  confirm: boolean;
};

type CheckedSplit = {
  receipt_id: string;
  shares: { participant_id: string; amount_minor: number }[];
  receipt_total_minor: number;
  open_items_minor: number;
  open_item_count: number;
  pending_adjustments_minor: number;
  pending_adjustment_count: number;
  issues: string[];
  confirmed: boolean;
};

const modes: { value: SplitMode; description: string }[] = [
  { value: "self_claim", description: "Guests will choose the items they shared." },
  { value: "host_assigned", description: "Assign every item before you confirm." },
  { value: "hybrid", description: "Assign any items you know and leave the rest open for claims." },
];

const adjustmentLabels = { tax: "Tax", tip: "Tip", fee: "Fee", discount: "Discount" };

export default function SplitConfiguration({
  receiptId,
  receipt,
  participants,
  reviewingInvites,
  onReviewChange,
  onBack,
}: {
  receiptId: string;
  receipt: ConfirmedReceipt;
  participants: ParticipantSnapshot;
  reviewingInvites: boolean;
  onReviewChange: (reviewing: boolean) => void;
  onBack: () => void;
}) {
  const people = participants.guests.map(({ number, display }) => ({ id: number, label: display }));
  if (participants.include_host) people.unshift({ id: "host", label: "You (host)" });
  const names = new Map(people.map(({ id, label }) => [id, label]));

  const [mode, setMode] = useState<SplitMode | null>(null);
  const [assignments, setAssignments] = useState<Record<string, string[]>>({});
  const [openItem, setOpenItem] = useState<string | null>(null);
  const [adjustments, setAdjustments] = useState<Record<string, AdjustmentRule>>(
    () => Object.fromEntries(receipt.adjustments.map(({ id }) => [id, { method: "proportional" }])),
  );
  const [result, setResult] = useState<CheckedSplit | null>(null);
  const [pending, setPending] = useState<"preview" | "confirm" | null>(null);
  const [error, setError] = useState<string | null>(null);

  const configuration = mode && {
    receipt,
    participants: {
      phone_numbers: participants.guests.map(({ number }) => number),
      include_host: participants.include_host,
    },
    mode,
    assignments: mode === "self_claim" ? {} : assignments,
    adjustment_rules: adjustments,
    confirm: true,
  } satisfies SplitRequest;

  function clearResult() {
    setResult(null);
    setError(null);
  }

  function toggleAssignment(itemId: string, participantId: string, checked: boolean) {
    setAssignments((current) => {
      const selected = current[itemId] ?? [];
      return {
        ...current,
        [itemId]: checked
          ? [...selected, participantId]
          : selected.filter((id) => id !== participantId),
      };
    });
    clearResult();
  }

  function changeAdjustment(id: string, rule: AdjustmentRule) {
    setAdjustments((current) => ({ ...current, [id]: rule }));
    clearResult();
  }

  async function checkSplit(confirm: boolean) {
    if (!configuration || pending) return;
    if (Object.values(adjustments).some((rule) => rule.method === "one_person" && !rule.participant_id)) {
      setError("Choose a participant for each adjustment assigned to one person.");
      return;
    }
    setPending(confirm ? "confirm" : "preview");
    setError(null);
    try {
      const response = await fetch(`/api/receipts/${receiptId}/split`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({ ...configuration, confirm }),
      });
      const payload = await response.json().catch(() => null);
      if (!response.ok || payload?.receipt_id !== receiptId || !Array.isArray(payload?.shares)) {
        setError(typeof payload?.detail === "string" ? payload.detail : "Could not check the split.");
        return;
      }
      setResult(payload);
    } catch {
      setError("Could not reach the receipt API. Try again.");
    } finally {
      setPending(null);
    }
  }

  if (reviewingInvites && configuration && result?.confirmed) {
    return (
      <InvitationReview
        receiptId={receiptId}
        configuration={configuration}
        participants={participants}
        openItemCount={result.open_item_count}
        onBack={() => onReviewChange(false)}
      />
    );
  }

  return (
    <section className={styles.panel} aria-labelledby="split-mode-title">
      <header className={styles.header}>
        <h2 id="split-mode-title">How should items be split?</h2>
        <p>{receipt.merchant} · {money(receipt.total_minor)} · {people.length} {people.length === 1 ? "participant" : "participants"}</p>
      </header>

      <fieldset className={styles.group} disabled={pending !== null}>
        <legend>Split mode</legend>
        <div className={styles.modes}>
          {modes.map((option) => (
            <label className={styles.mode} key={option.value}>
              <input
                type="radio"
                name="split-mode"
                value={option.value}
                checked={mode === option.value}
                onChange={() => {
                  setMode(option.value);
                  setOpenItem(null);
                  clearResult();
                }}
              />
              <span><strong>{splitModeLabels[option.value]}</strong><small>{option.description}</small></span>
            </label>
          ))}
        </div>
      </fieldset>

      {mode && (
        <>
          <section className={styles.section} aria-labelledby="assignment-title">
            <h3 id="assignment-title">Item assignments</h3>
            {mode === "self_claim" ? (
              <p className={styles.help}>All {receipt.items.length} {receipt.items.length === 1 ? "item is" : "items are"} open for claims.</p>
            ) : (
              <ul className={styles.list}>
                {receipt.items.map((item) => {
                  const assigned = assignments[item.id] ?? [];
                  const open = openItem === item.id;
                  return (
                    <li key={item.id} className={styles.row}>
                      <div className={styles.rowTop}>
                        <div>
                          <strong>{item.description}</strong>
                          <small>{assigned.length ? assigned.map((id) => names.get(id)).join(", ") : mode === "hybrid" ? "Open for claims" : "Needs assignment"}</small>
                        </div>
                        <span>{money(item.amount_minor)}</span>
                        <button
                          type="button"
                          className={styles.secondary}
                          aria-label={`${assigned.length ? "Edit assignment for" : "Assign"} ${item.description}`}
                          aria-expanded={open}
                          disabled={pending !== null}
                          onClick={() => setOpenItem(open ? null : item.id)}
                        >
                          {assigned.length ? "Edit" : "Assign"}
                        </button>
                      </div>
                      {open && (
                        <fieldset className={styles.itemPicker} disabled={pending !== null}>
                          <legend>Share {item.description} equally between</legend>
                          {people.map((person) => (
                            <label key={person.id}>
                              <input
                                type="checkbox"
                                checked={assigned.includes(person.id)}
                                onChange={(event) => toggleAssignment(item.id, person.id, event.target.checked)}
                              />
                              {person.label}
                            </label>
                          ))}
                        </fieldset>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
          </section>

          <section className={styles.section} aria-labelledby="adjustment-title">
            <h3 id="adjustment-title">Taxes, tips, fees, and discounts</h3>
            {receipt.adjustments.length === 0 ? (
              <p className={styles.help}>This receipt has no adjustments.</p>
            ) : (
              <>
                <p className={styles.help}>Choose how each adjustment is shared. By-item rules wait until all items are assigned or claimed.</p>
                <ul className={styles.list}>
                  {receipt.adjustments.map((row) => {
                    const rule = adjustments[row.id];
                    const label = row.description || adjustmentLabels[row.kind];
                    return (
                      <li key={row.id} className={styles.charge}>
                        <div>
                          <strong>{label}</strong>
                          <small>{adjustmentLabels[row.kind]} · {money(row.amount_minor)}</small>
                        </div>
                        <label className={styles.field}>
                          <span>Split rule</span>
                          <select
                            aria-label={`Split rule for ${label}`}
                            value={rule.method}
                            disabled={pending !== null}
                            onChange={(event) => changeAdjustment(row.id, {
                              method: event.target.value as AdjustmentMethod,
                            })}
                          >
                            <option value="proportional">By item share</option>
                            <option value="equal">Equally</option>
                            <option value="one_person">One participant</option>
                          </select>
                        </label>
                        {rule.method === "one_person" && (
                          <label className={styles.field}>
                            <span>Participant</span>
                            <select
                              aria-label={`Participant for ${label}`}
                              value={rule.participant_id ?? ""}
                              disabled={pending !== null}
                              onChange={(event) => changeAdjustment(row.id, {
                                method: rule.method,
                                participant_id: event.target.value || undefined,
                              })}
                            >
                              <option value="">Choose a participant</option>
                              {people.map(({ id, label: name }) => <option key={id} value={id}>{name}</option>)}
                            </select>
                          </label>
                        )}
                      </li>
                    );
                  })}
                </ul>
              </>
            )}
          </section>
        </>
      )}

      {error && <p className={styles.error} role="alert">{error}</p>}
      {result && (
        <div className={styles.preview} role="status">
          <h3>{result.confirmed ? "Split configuration confirmed" : "Split preview"}</h3>
          <dl>
            {result.shares.map(({ participant_id, amount_minor }) => (
              <div key={participant_id}><dt>{names.get(participant_id)}</dt><dd>{money(amount_minor)}</dd></div>
            ))}
            {result.open_item_count > 0 && (
              <div>
                <dt>{result.open_item_count} {result.open_item_count === 1 ? "open item" : "open items"}</dt>
                <dd>{money(result.open_items_minor)}</dd>
              </div>
            )}
            {result.pending_adjustment_count > 0 && (
              <div><dt>Adjustments awaiting item claims</dt><dd>{money(result.pending_adjustments_minor)}</dd></div>
            )}
            <div className={styles.total}><dt>Receipt total</dt><dd>{money(result.receipt_total_minor)}</dd></div>
          </dl>
          {result.issues.map((issue) => <p key={issue} className={styles.error}>{issue}</p>)}
        </div>
      )}

      <div className={styles.actions}>
        <button type="button" className={styles.secondary} disabled={pending !== null} onClick={onBack}>
          Back to participants
        </button>
        <button type="button" className={styles.secondary} disabled={!mode || pending !== null || result?.confirmed} onClick={() => checkSplit(false)}>
          {pending === "preview" ? "Checking…" : "Preview split"}
        </button>
        {result?.confirmed ? (
          <button type="button" className={styles.primary} onClick={() => onReviewChange(true)}>
            Continue to review and send
          </button>
        ) : (
          <button type="button" className={styles.primary} disabled={!mode || pending !== null} onClick={() => checkSplit(true)}>
            {pending === "confirm" ? "Confirming…" : "Confirm split configuration"}
          </button>
        )}
      </div>
    </section>
  );
}
