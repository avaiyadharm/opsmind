import { OpsMindLogo } from "@/components/layout/opsmind-logo";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2">
          <OpsMindLogo />
        </div>
        {children}
        <p className="mt-6 text-center text-xs text-muted-foreground">Authorized infrastructure monitoring only.</p>
      </div>
    </div>
  );
}
