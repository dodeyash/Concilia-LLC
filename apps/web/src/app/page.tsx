import Link from "next/link";

export default function Home() {
  return (
    <main className="mx-auto flex min-h-screen w-full max-w-6xl flex-col px-6 py-8 sm:px-10 lg:px-12">
      <header className="flex items-center gap-3">
        <span className="grid size-10 place-items-center rounded-2xl bg-emerald-400 font-bold text-emerald-950">
          ES
        </span>
        <span className="font-semibold tracking-tight">Expense Split</span>
      </header>

      <section className="flex flex-1 flex-col justify-center py-16 lg:py-20">
        <div>
          <p className="mb-5 text-sm font-semibold uppercase tracking-[0.2em] text-emerald-300">
            Clear splits. Exact totals.
          </p>
          <h1 className="max-w-3xl text-5xl font-semibold tracking-[-0.04em] text-white sm:text-6xl lg:text-7xl">
            Turn a shared receipt into a settlement everyone understands.
          </h1>
          <p className="mt-7 max-w-2xl text-lg leading-8 text-slate-300">
            Add a receipt to start a new split.
          </p>
          <Link
            href="/splits/new"
            className="mt-8 inline-flex items-center rounded-xl bg-emerald-400 px-5 py-3 font-semibold text-emerald-950 transition-colors hover:bg-emerald-300 focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-emerald-300"
          >
            + Create a Split
          </Link>

          <div className="mt-10 flex flex-wrap gap-3 text-sm text-slate-300">
            {["Human-confirmed AI", "Deterministic math", "No app required"].map(
              (value) => (
                <span
                  key={value}
                  className="rounded-full border border-white/10 bg-white/5 px-4 py-2"
                >
                  {value}
                </span>
              ),
            )}
          </div>
        </div>
      </section>

      <footer className="border-t border-white/10 py-6 text-sm text-slate-500">
        Non-custodial by design. Financial totals remain server-authoritative.
      </footer>
    </main>
  );
}
