"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { FormEvent, useEffect, useState } from "react";
import { DemoAccounts, type DemoAccount } from "@/components/demo-accounts";
import { api } from "@/lib/api";

export default function SignInPage() {
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api("/api/auth/me").then(() => router.replace("/support"), () => undefined);
  }, [router]);

  function onSubmit(e: FormEvent) {
    e.preventDefault();
    signIn(email, password);
  }

  function fill(account: DemoAccount) {
    setEmail(account.email);
    setPassword(account.password);
    setError(null);
  }

  async function signIn(email: string, password: string) {
    setBusy(true);
    setError(null);
    try {
      await api("/api/auth/login", { method: "POST", body: { email, password } });
      router.push("/support");
    } catch (err) {
      setError((err as Error).message);
      setBusy(false);
    }
  }

  return (
    <main className="flex min-h-screen items-center justify-center gap-space-lg bg-surface px-margin py-space-lg">
      <div className="flex w-full max-w-[880px] flex-col items-start gap-space-lg md:flex-row">
        <div className="w-full max-w-[400px]">
          <div className="mb-space-lg flex items-center gap-space-sm">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-primary font-headline-sm text-on-primary">
              C
            </div>
            <span className="font-headline-md text-on-surface">Customer Support Agent</span>
          </div>

          <div className="rounded-xl border border-outline-variant bg-surface-container-low p-space-lg">
            <h1 className="font-headline-sm text-on-surface">Sign in to your account</h1>
            <p className="mt-1 font-body-sm text-on-surface-variant">Shopnest customers: use your store login.</p>

            <form onSubmit={onSubmit} className="mt-space-lg flex flex-col gap-space-md">
              <label className="flex flex-col gap-space-xs">
                <span className="font-label-md text-on-surface-variant">Email</span>
                <div className="relative">
                  <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[19px] text-outline">
                    mail
                  </span>
                  <input
                    type="email"
                    required
                    autoComplete="username"
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="jane.doe@example.com"
                    className="h-11 w-full rounded-lg bg-surface-container pl-10 pr-3.5 font-body-md text-on-surface placeholder:text-outline/60 focus:outline-none focus:ring-2 focus:ring-primary-container"
                  />
                </div>
              </label>

              <label className="flex flex-col gap-space-xs">
                <span className="font-label-md text-on-surface-variant">Password</span>
                <div className="relative">
                  <span className="material-symbols-outlined pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-[19px] text-outline">
                    lock
                  </span>
                  <input
                    type={showPassword ? "text" : "password"}
                    required
                    autoComplete="current-password"
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    className="h-11 w-full rounded-lg bg-surface-container pl-10 pr-10 font-mono-md text-on-surface focus:outline-none focus:ring-2 focus:ring-primary-container"
                  />
                  <button
                    type="button"
                    aria-label={showPassword ? "Hide password" : "Show password"}
                    onClick={() => setShowPassword((v) => !v)}
                    className="absolute right-3 top-1/2 -translate-y-1/2 rounded p-1 text-outline hover:text-on-surface"
                  >
                    <span className="material-symbols-outlined text-[19px] leading-none">
                      {showPassword ? "visibility_off" : "visibility"}
                    </span>
                  </button>
                </div>
              </label>

              {error && (
                <p role="alert" className="flex items-center gap-2 font-body-sm text-error">
                  <span className="material-symbols-outlined text-[18px]">error</span>
                  {error}
                </p>
              )}

              <button
                type="submit"
                disabled={busy}
                className="mt-space-sm flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-primary-container font-label-lg font-semibold text-on-primary-fixed transition-all hover:bg-primary-fixed-dim disabled:opacity-60"
              >
                <span>{busy ? "Signing in…" : "Sign in"}</span>
                <span className="material-symbols-outlined text-[20px]">arrow_forward</span>
              </button>
            </form>
          </div>

          <p className="mt-space-md text-center font-body-sm text-on-surface-variant">
            Support staff?{" "}
            <Link href="/desk" className="text-primary hover:underline">
              Open the Desk
            </Link>
          </p>
        </div>
        <div className="w-full md:max-w-[440px]">
          <DemoAccounts kind="customer" onPick={fill} />
        </div>
      </div>
    </main>
  );
}
