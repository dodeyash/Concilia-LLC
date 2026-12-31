import Link from "next/link";

import SplitFlow from "./split-flow";
import styles from "./receipt-input.module.css";

export default function NewSplitPage() {
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <Link href="/draft" className={styles.brand}>
          SplitDraft
        </Link>
        <Link href="/draft" className={styles.close} aria-label="Close create split">
          ×
        </Link>
      </header>

      <SplitFlow />
    </main>
  );
}
