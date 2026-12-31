import type { Metadata } from "next";

import GuestInvitation from "./guest-invitation";
import styles from "../splits/new/receipt-input.module.css";

export const metadata: Metadata = {
  title: "Split invitation",
  referrer: "no-referrer",
  robots: { index: false, follow: false },
};

export default function InvitePage() {
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <span className={styles.brand}>SplitDraft</span>
      </header>
      <GuestInvitation />
    </main>
  );
}
