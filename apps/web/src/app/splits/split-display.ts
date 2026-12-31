const usd = new Intl.NumberFormat("en-US", { currency: "USD", style: "currency" });

export const money = (minor: number) => usd.format(minor / 100);

export const splitModeLabels = {
  self_claim: "Self-claim",
  host_assigned: "Host-assigned",
  hybrid: "Hybrid",
};

export type SplitMode = keyof typeof splitModeLabels;

export type ReceiptItem = { id: string; description: string; amount_minor: number };
export type AdjustmentKind = "tax" | "tip" | "fee" | "discount";
export type AdjustmentMethod = "proportional" | "equal" | "one_person";
export type AdjustmentAmount = { kind: AdjustmentKind; amount_minor: number };
export type ConfirmedReceipt = {
  merchant: string;
  date: string;
  category: string;
  total_minor: number;
  items: ReceiptItem[];
  adjustments: (ReceiptItem & AdjustmentAmount)[];
};

export const hostKeyStorage = (receiptId: string) => `split-draft:host-key:${receiptId}`;
