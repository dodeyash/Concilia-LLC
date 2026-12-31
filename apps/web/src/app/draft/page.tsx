import ExpenseBuilder from "./expense-builder";
import styles from "./draft.module.css";
import Link from "next/link";

export default function DraftExpensePage() {
  return (
    <main className={styles.page}>
      <header className={styles.header}>
        <a href="/" className={styles.brand}>
          SplitDraft
        </a>
        <Link href="/splits/new" className={styles.createButton}>
          + Create a Split
        </Link>
      </header>
      <section className={styles.intro}>
        <p className={styles.eyebrow}>WORKING PRODUCT DRAFT</p>
        <h1>Turn a receipt into an exact, explainable split.</h1>
        <p>
          Add people and line items, choose equal or percentage splitting, then
          preview or save the result. Every cent is assigned by the Python
          allocation engine.
        </p>
      </section>
      <ExpenseBuilder />
    </main>
  );
}
