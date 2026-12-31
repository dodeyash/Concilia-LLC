"use client";

import { useState } from "react";

import ReceiptInput from "./receipt-input";
import styles from "./receipt-input.module.css";

export type SplitStep = 1 | 2 | 3 | 4 | 5;

const flowSteps = ["Receipt", "Processing", "Participants", "Split mode", "Review", "Tracking"];

export default function SplitFlow() {
  const [step, setStep] = useState<SplitStep>(1);

  function changeStep(next: SplitStep) {
    setStep(next);
    if (next >= 3) window.scrollTo({ top: 0 });
  }

  return (
    <>
      <nav className={styles.progress} aria-label="Create a split progress">
        {flowSteps.map((label, index) => (
          <div
            key={label}
            className={index + 1 === step ? styles.currentStep : styles.futureStep}
            aria-current={index + 1 === step ? "step" : undefined}
          >
            <span>{index + 1}</span>
            <strong>{label}</strong>
          </div>
        ))}
      </nav>

      {step < 3 && (
        <section className={styles.hero}>
          <p className={styles.eyebrow}>CREATE A SPLIT · STEP {step} OF 6</p>
          <h1>{step === 1 ? "How would you like to add the receipt?" : "Prepare your receipt"}</h1>
          <p>
            {step === 1
              ? "Choose how to add your receipt, then confirm your selection."
              : "Review the receipt and confirm the total before selecting participants."}
          </p>
        </section>
      )}
      <ReceiptInput step={step} onStepChange={changeStep} />
    </>
  );
}
