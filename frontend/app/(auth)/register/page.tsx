"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Card, Input, Label } from "@/components/ui/primitives";
import { api } from "@/services/api";
import { useAuth } from "@/stores/auth";
import type { Tokens } from "@/types/api";

export default function RegisterPage() {
  const router = useRouter();
  const setToken = useAuth((s) => s.setToken);
  const [form, setForm] = useState({ name: "", email: "", password: "", organization_name: "" });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) => setForm({ ...form, [k]: e.target.value });

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    if (!form.name.trim()) return setError("Name is required");
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(form.email)) return setError("Enter a valid email address");
    if (form.password.length < 10 || !/\d/.test(form.password) || !/[a-z]/i.test(form.password))
      return setError("Password must be at least 10 characters and contain letters and digits");
    setBusy(true);
    try {
      await api("/auth/register", { method: "POST", json: { ...form, organization_name: form.organization_name || null } });
      const t = await api<Tokens>("/auth/login", { method: "POST", json: { email: form.email, password: form.password } });
      setToken(t.access_token);
      router.replace("/overview");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Registration failed");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className="p-6">
      <h1 className="text-base font-semibold">Create your organization</h1>
      <p className="mt-1 text-sm text-muted-foreground">You will be the organization administrator.</p>
      <form onSubmit={submit} className="mt-5 space-y-3" noValidate>
        {(
          [
            ["name", "Full name", "text", "name"],
            ["email", "Work email", "email", "email"],
            ["password", "Password", "password", "new-password"],
            ["organization_name", "Organization (optional)", "text", "organization"],
          ] as const
        ).map(([k, label, type, ac]) => (
          <div key={k} className="space-y-1.5">
            <Label htmlFor={k}>{label}</Label>
            <Input id={k} type={type} autoComplete={ac} value={form[k]} onChange={set(k)} />
          </div>
        ))}
        {error && (
          <p role="alert" className="text-sm text-danger">
            {error}
          </p>
        )}
        <Button type="submit" className="w-full" disabled={busy}>
          {busy ? "Creating…" : "Create account"}
        </Button>
      </form>
      <p className="mt-4 text-center text-xs text-muted-foreground">
        Already registered?{" "}
        <Link href="/login" className="text-primary hover:underline">
          Sign in
        </Link>
      </p>
    </Card>
  );
}
