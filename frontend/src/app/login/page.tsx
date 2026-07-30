"use client";

import { motion } from "framer-motion";
import { ArrowRight, Eye, EyeOff, ShieldCheck } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Wordmark } from "@/components/Logo";
import { Spinner } from "@/components/ui";
import { ApiError, HOME_FOR, login } from "@/lib/api";

const DEMO = [
  { label: "City Administrator", email: "admin@nirmol.gov.bd", blurb: "Full city view + AI analytics" },
  { label: "Station Manager", email: "sts.utn.s1@nirmol.gov.bd", blurb: "Live control room" },
  { label: "Landfill Manager", email: "landfill.mat@nirmol.gov.bd", blurb: "Fleet + truck dispatch" },
  { label: "Van Driver", email: "driver1001@nirmol.gov.bd", blurb: "Optimised pickup queue" },
  { label: "Area Head", email: "areahead.utn@nirmol.gov.bd", blurb: "Ward oversight" },
];

const DEMO_PASSWORD = "Nirmol@2026";

export default function LoginPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [show, setShow] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const user = await login(email.trim(), password);
      router.replace(HOME_FOR[user.role]);
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.message
          : "Could not reach the server. Is the API running?",
      );
      setBusy(false);
    }
  };

  const useDemo = (demoEmail: string) => {
    setEmail(demoEmail);
    setPassword(DEMO_PASSWORD);
    setError(null);
  };

  return (
    <div className="grid min-h-screen lg:grid-cols-2">
      {/* ------------------------------------------------ story panel */}
      <div className="relative hidden overflow-hidden bg-brand-950 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="grid-bg absolute inset-0 opacity-40" />
        <div
          className="absolute -right-32 -top-32 h-96 w-96 rounded-full bg-brand-500/20 blur-3xl"
          aria-hidden
        />
        <div
          className="absolute -bottom-40 -left-24 h-96 w-96 rounded-full bg-brand-400/10 blur-3xl"
          aria-hidden
        />

        <div className="relative">
          <Wordmark className="[&_span]:text-white [&_span.text-muted]:text-brand-300/70" />
        </div>

        <motion.div
          initial={{ opacity: 0, y: 16 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
          className="relative max-w-md"
        >
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-brand-400">
            The clean-city operating system
          </p>
          <h2 className="mt-4 text-4xl font-extrabold leading-tight tracking-tight">
            Every kilogram,
            <br />
            <span className="text-brand-400">accounted for.</span>
          </h2>
          <p className="mt-5 text-sm leading-relaxed text-brand-100/70">
            From the bag Mrs. Rahman leaves at her gate to the moment it is weighed into the
            landfill — one unbroken chain, visible to everyone who needs it, optimised by a
            system that thinks ahead.
          </p>

          <div className="mt-9 flex items-center gap-2 text-[11px] font-bold uppercase tracking-wider text-brand-300/80">
            {["House", "Van", "STS", "Truck", "Landfill"].map((step, i) => (
              <span key={step} className="flex items-center gap-2">
                {i > 0 && <span className="text-brand-500/50">→</span>}
                <span>{step}</span>
              </span>
            ))}
          </div>
        </motion.div>

        <div className="relative flex items-center gap-2 text-[11px] text-brand-300/60">
          <ShieldCheck className="h-3.5 w-3.5" />
          <span>Role-based access · encrypted credentials · full audit trail</span>
        </div>
      </div>

      {/* ------------------------------------------------- form panel */}
      <div className="flex items-center justify-center p-6 sm:p-10">
        <div className="w-full max-w-sm">
          <div className="mb-8 lg:hidden">
            <Wordmark />
          </div>

          <h1 className="text-2xl font-extrabold tracking-tight">Sign in</h1>
          <p className="mt-1.5 text-sm text-muted">
            Welcome back. Choose your role below to explore a demo account.
          </p>

          <form onSubmit={submit} className="mt-7 space-y-4">
            <div>
              <label htmlFor="email" className="label">
                Email
              </label>
              <input
                id="email"
                type="email"
                autoComplete="username"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="input"
                placeholder="you@nirmol.gov.bd"
              />
            </div>

            <div>
              <label htmlFor="password" className="label">
                Password
              </label>
              <div className="relative">
                <input
                  id="password"
                  type={show ? "text" : "password"}
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="input pr-11"
                  placeholder="••••••••"
                />
                <button
                  type="button"
                  onClick={() => setShow((s) => !s)}
                  className="absolute right-2 top-1/2 -translate-y-1/2 rounded-lg p-2 text-muted transition hover:text-[rgb(var(--text))]"
                  aria-label={show ? "Hide password" : "Show password"}
                >
                  {show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                </button>
              </div>
            </div>

            {error && (
              <motion.p
                initial={{ opacity: 0, y: -4 }}
                animate={{ opacity: 1, y: 0 }}
                role="alert"
                className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300"
              >
                {error}
              </motion.p>
            )}

            <button type="submit" disabled={busy} className="btn-primary w-full">
              {busy ? <Spinner /> : <>Sign in <ArrowRight className="h-4 w-4" /></>}
            </button>
          </form>

          <div className="mt-7">
            <div className="flex items-center gap-3">
              <div className="h-px flex-1 bg-[rgb(var(--border))]" />
              <span className="text-[10px] font-bold uppercase tracking-wider text-muted">
                Demo accounts
              </span>
              <div className="h-px flex-1 bg-[rgb(var(--border))]" />
            </div>

            <div className="mt-3 space-y-1.5">
              {DEMO.map((d) => (
                <button
                  key={d.email}
                  onClick={() => useDemo(d.email)}
                  className="flex w-full items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-left transition hover:border-brand-400 hover:surface-2"
                >
                  <div className="min-w-0">
                    <p className="text-xs font-semibold">{d.label}</p>
                    <p className="truncate text-[10px] text-muted">{d.blurb}</p>
                  </div>
                  <ArrowRight className="h-3.5 w-3.5 shrink-0 text-muted" />
                </button>
              ))}
            </div>

            <p className="mt-3 text-center text-[10px] text-muted">
              All demo accounts use the password{" "}
              <code className="rounded bg-[rgb(var(--surface-2))] px-1 py-0.5 font-mono">
                {DEMO_PASSWORD}
              </code>
            </p>
          </div>

          <p className="mt-6 text-center text-xs text-muted">
            A resident?{" "}
            <Link href="/register" className="font-semibold text-brand-600 hover:underline dark:text-brand-400">
              Create an account
            </Link>
          </p>
        </div>
      </div>
    </div>
  );
}
