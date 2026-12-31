import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";

import styles from "../../new/receipt-input.module.css";
import TrackingDashboard from "./tracking-dashboard";

export const metadata: Metadata = {
  title: "Split tracking",
  robots: { index: false, follow: false },
};

export default function TrackingPage({
  params,
}: {
  params: Promise<{ receiptId: string }>;
}) {
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <Link href="/" className={styles.brand}>SplitDraft</Link>
        <Link href="/splits/new">Create a Split</Link>
      </header>
      <Suspense fallback={<p role="status">Loading tracking…</p>}>
        <TrackingContent params={params} />
      </Suspense>
    </main>
  );
}

async function TrackingContent({ params }: { params: Promise<{ receiptId: string }> }) {
  const { receiptId } = await params;
  return <TrackingDashboard key={receiptId} receiptId={receiptId} />;
}
