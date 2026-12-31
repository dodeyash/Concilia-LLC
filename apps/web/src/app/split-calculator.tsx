"use client";

import { FormEvent, useRef, useState } from "react";

type SplitMethod = "equal" | "percentage";

type Participant = {
  id: string;
  name: string;
  percentage: string;
};

type AllocationShare = {
  participant_id: string;
  final_minor: number;
  received_remainder_minor: boolean;
};

type AllocationResponse = {
  amount_minor: number;
  allocated_minor: number;
  currency: string;
  method: SplitMethod;
  shares: AllocationShare[];
};

const initialParticipants: Participant[] = [
  { id: "person-1", name: "You", percentage: "50" },
  { id: "person-2", name: "Friend", percentage: "50" },
];

function dollarsToMinorUnits(value: string): number | null {
  const normalized = value.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) {
    return null;
  }

  const [whole, fraction = ""] = normalized.split(".");
  const amount = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  return Number.isSafeInteger(amount) && amount > 0 ? amount : null;
}

function percentageToHundredths(value: string): number | null {
  const normalized = value.trim();
  if (!/^\d+(\.\d{1,2})?$/.test(normalized)) {
    return null;
  }

  const [whole, fraction = ""] = normalized.split(".");
  const percentage = Number(whole) * 100 + Number(fraction.padEnd(2, "0"));
  return Number.isSafeInteger(percentage) ? percentage : null;
}

function formatMoney(amountMinor: number, currency: string): string {
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
  }).format(amountMinor / 100);
}

function errorMessage(payload: unknown, status: number): string {
  if (payload && typeof payload === "object" && "detail" in payload) {
    const detail = payload.detail;
    if (typeof detail === "string") {
      return detail;
    }
    if (Array.isArray(detail)) {
      const messages = detail
        .map((item) =>
          item && typeof item === "object" && "msg" in item
            ? String(item.msg)
            : null,
        )
        .filter(Boolean);
      if (messages.length > 0) {
        return messages.join(" ");
      }
    }
  }
  return `The split could not be calculated (HTTP ${status}).`;
}

export default function SplitCalculator() {
  const nextParticipantNumber = useRef(3);
  const [amount, setAmount] = useState("48.75");
  const [method, setMethod] = useState<SplitMethod>("equal");
  const [participants, setParticipants] =
    useState<Participant[]>(initialParticipants);
  const [result, setResult] = useState<AllocationResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  function updateParticipant(
    participantId: string,
    field: "name" | "percentage",
    value: string,
  ) {
    setParticipants((current) =>
      current.map((participant) =>
        participant.id === participantId
          ? { ...participant, [field]: value }
          : participant,
      ),
    );
    setResult(null);
  }

  function addParticipant() {
    const participantNumber = nextParticipantNumber.current;
    nextParticipantNumber.current += 1;
    setParticipants((current) => [
      ...current,
      {
        id: `person-${participantNumber}`,
        name: `Person ${participantNumber}`,
        percentage: "0",
      },
    ]);
    setResult(null);
  }

  function removeParticipant(participantId: string) {
    setParticipants((current) =>
      current.filter((participant) => participant.id !== participantId),
    );
    setResult(null);
  }

  async function calculateSplit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError(null);
    setResult(null);

    const amountMinor = dollarsToMinorUnits(amount);
    if (amountMinor === null) {
      setError("Enter a positive amount with no more than two decimal places.");
      return;
    }

    if (participants.some((participant) => !participant.name.trim())) {
      setError("Every participant needs a name.");
      return;
    }

    if (method === "percentage") {
      const percentages = participants.map((participant) =>
        percentageToHundredths(participant.percentage),
      );
      if (percentages.some((percentage) => percentage === null)) {
        setError("Use percentages with no more than two decimal places.");
        return;
      }
      const total = percentages.reduce<number>(
        (sum, percentage) => sum + (percentage ?? 0),
        0,
      );
      if (total !== 10_000) {
        setError("Percentage shares must total exactly 100%.");
        return;
      }
    }

    setPending(true);
    try {
      const response = await fetch("/api/allocations/preview", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          amount_minor: amountMinor,
          currency: "USD",
          method,
          targets: participants.map((participant) => ({
            participant_id: participant.id,
            ...(method === "percentage"
              ? { percentage: participant.percentage }
              : {}),
          })),
        }),
      });
      const payload: unknown = await response.json();
      if (!response.ok) {
        setError(errorMessage(payload, response.status));
        return;
      }
      setResult(payload as AllocationResponse);
    } catch {
      setError(
        "The Python API is unavailable. Make sure `make dev-api` is running.",
      );
    } finally {
      setPending(false);
    }
  }

  const namesById = new Map(
    participants.map((participant) => [participant.id, participant.name]),
  );

  return (
    <div className="rounded-[2rem] border border-white/10 bg-white/[0.07] p-6 shadow-2xl shadow-emerald-950/30 backdrop-blur sm:p-8">
      <div className="flex items-start justify-between gap-5 border-b border-white/10 pb-5">
        <div>
          <p className="text-sm font-medium text-emerald-300">Live calculator</p>
          <h2 className="mt-1 text-2xl font-semibold tracking-tight text-white">
            Preview a split
          </h2>
        </div>
        <span className="mt-2 size-3 shrink-0 rounded-full bg-emerald-400 shadow-[0_0_18px_rgba(52,211,153,0.8)]" />
      </div>

      <form className="mt-6 space-y-6" onSubmit={calculateSplit}>
        <div>
          <label
            className="text-sm font-medium text-slate-300"
            htmlFor="expense-amount"
          >
            Expense total
          </label>
          <div className="mt-2 flex items-center rounded-2xl border border-white/10 bg-black/20 px-4 focus-within:border-emerald-400/60">
            <span className="text-slate-400">$</span>
            <input
              className="min-w-0 flex-1 bg-transparent px-2 py-3.5 text-lg font-semibold text-white outline-none"
              id="expense-amount"
              inputMode="decimal"
              onChange={(event) => {
                setAmount(event.target.value);
                setResult(null);
              }}
              value={amount}
            />
            <span className="text-xs font-semibold tracking-wider text-slate-500">
              USD
            </span>
          </div>
        </div>

        <fieldset>
          <legend className="text-sm font-medium text-slate-300">
            Split method
          </legend>
          <div className="mt-2 grid grid-cols-2 gap-2 rounded-2xl bg-black/20 p-1.5">
            {(["equal", "percentage"] as const).map((option) => (
              <label
                className={`cursor-pointer rounded-xl px-3 py-2.5 text-center text-sm font-medium transition ${
                  method === option
                    ? "bg-emerald-400 text-emerald-950"
                    : "text-slate-400 hover:text-white"
                }`}
                key={option}
              >
                <input
                  checked={method === option}
                  className="sr-only"
                  name="split-method"
                  onChange={() => {
                    setMethod(option);
                    setResult(null);
                    setError(null);
                  }}
                  type="radio"
                  value={option}
                />
                {option === "equal" ? "Equal" : "Percentage"}
              </label>
            ))}
          </div>
        </fieldset>

        <div>
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-slate-300">People</p>
            <button
              className="text-sm font-medium text-emerald-300 hover:text-emerald-200 disabled:cursor-not-allowed disabled:text-slate-600"
              disabled={participants.length >= 10}
              onClick={addParticipant}
              type="button"
            >
              + Add person
            </button>
          </div>

          <div className="mt-2 space-y-2">
            {participants.map((participant, index) => (
              <div
                className="flex items-center gap-2 rounded-2xl border border-white/10 bg-black/20 p-2"
                key={participant.id}
              >
                <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-white/5 text-sm font-semibold text-slate-300">
                  {index + 1}
                </span>
                <label className="sr-only" htmlFor={`${participant.id}-name`}>
                  Participant {index + 1} name
                </label>
                <input
                  className="min-w-0 flex-1 bg-transparent px-1 py-2 text-sm text-white outline-none placeholder:text-slate-600"
                  id={`${participant.id}-name`}
                  onChange={(event) =>
                    updateParticipant(participant.id, "name", event.target.value)
                  }
                  placeholder="Name"
                  value={participant.name}
                />
                {method === "percentage" && (
                  <div className="flex w-24 items-center rounded-xl bg-white/5 px-2">
                    <label
                      className="sr-only"
                      htmlFor={`${participant.id}-percentage`}
                    >
                      {participant.name || `Participant ${index + 1}`} percentage
                    </label>
                    <input
                      className="min-w-0 flex-1 bg-transparent py-2 text-right text-sm text-white outline-none"
                      id={`${participant.id}-percentage`}
                      inputMode="decimal"
                      onChange={(event) =>
                        updateParticipant(
                          participant.id,
                          "percentage",
                          event.target.value,
                        )
                      }
                      value={participant.percentage}
                    />
                    <span className="ml-1 text-sm text-slate-500">%</span>
                  </div>
                )}
                <button
                  aria-label={`Remove ${participant.name || `participant ${index + 1}`}`}
                  className="grid size-9 shrink-0 place-items-center rounded-xl text-slate-500 hover:bg-white/5 hover:text-white disabled:cursor-not-allowed disabled:opacity-30"
                  disabled={participants.length <= 2}
                  onClick={() => removeParticipant(participant.id)}
                  type="button"
                >
                  ×
                </button>
              </div>
            ))}
          </div>
        </div>

        {error && (
          <p
            aria-live="polite"
            className="rounded-2xl border border-rose-400/20 bg-rose-400/10 px-4 py-3 text-sm leading-6 text-rose-200"
          >
            {error}
          </p>
        )}

        <button
          className="w-full rounded-2xl bg-emerald-400 px-4 py-3.5 font-semibold text-emerald-950 transition hover:bg-emerald-300 disabled:cursor-wait disabled:opacity-60"
          disabled={pending}
          type="submit"
        >
          {pending ? "Calculating…" : "Calculate exact split"}
        </button>
      </form>

      {result && (
        <section
          aria-live="polite"
          className="mt-6 border-t border-white/10 pt-6"
        >
          <div className="flex items-end justify-between gap-4">
            <div>
              <p className="text-sm text-slate-400">Allocation result</p>
              <p className="mt-1 text-2xl font-semibold text-white">
                {formatMoney(result.allocated_minor, result.currency)}
              </p>
            </div>
            <span className="rounded-full bg-emerald-400/10 px-3 py-1 text-xs font-medium text-emerald-300">
              Exact total
            </span>
          </div>
          <ul className="mt-4 divide-y divide-white/10">
            {result.shares.map((share) => (
              <li
                className="flex items-center justify-between gap-4 py-3"
                key={share.participant_id}
              >
                <div>
                  <p className="font-medium text-white">
                    {namesById.get(share.participant_id) ?? "Participant"}
                  </p>
                  {share.received_remainder_minor && (
                    <p className="mt-0.5 text-xs text-slate-500">
                      Includes one rounding cent
                    </p>
                  )}
                </div>
                <p className="font-mono text-base text-emerald-300">
                  {formatMoney(share.final_minor, result.currency)}
                </p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
