import type { Metadata } from "next";
import Link from "next/link";

import styles from "../../new/receipt-input.module.css";
import TrackingDashboard from "./tracking-dashboard";

export const metadata: Metadata = {
  title: "Split tracking",
  robots: { index: false, follow: false },
};

export default async function TrackingPage({
  params,
}: {
  params: Promise<{ receiptId: string }>;
}) {
  const { receiptId } = await params;
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <Link href="/" className={styles.brand}>SplitDraft</Link>
        <Link href="/splits/new">Create a Split</Link>
      </header>
      <TrackingDashboard key={receiptId} receiptId={receiptId} />
    </main>
  );
}
