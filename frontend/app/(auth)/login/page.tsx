"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { api } from "@/services/api";
import { useAuth } from "@/stores/auth";
import type { Tokens } from "@/types/api";

export default function LoginPage() {
  const router = useRouter();
  const setToken = useAuth((s) => s.setToken);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!email.includes("@")) return setError("Enter a valid email address");
    if (!password) return setError("Enter your password");
    setBusy(true);
    try {
      const t = await api<Tokens>("/auth/login", { method: "POST", json: { email, password } });
      setToken(t.access_token);
      router.replace("/overview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Login failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-6">
      <h1 className="text-base font-semibold">Sign in</h1>
      <p className="mt-1 text-sm text-muted-foreground">Monitor, detect and investigate infrastructure incidents.</p>
      <form onSubmit={submit} className="mt-5 space-y-3" noValidate>
        <div className="space-y-1.5">
          <Label htmlFor="email">Email</Label>
          <Input id="email" type="email" autoComplete="email" value={email} onChange={(e) => setEmail(e.target.value)} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="password">Password</Label>
          <Input id="password" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        </div>
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" className="w-full" disabled={busy}>
          {busy ? "Signing in…" : "Sign in"}
        </Button>
      </form>
      <p className="mt-4 text-center text-xs text-muted-foreground">
        No account?{" "}
        <Link href="/register" className="text-primary hover:underline">
          Create an organization
        </Link>
      </p>
    </Card>
  );
}
