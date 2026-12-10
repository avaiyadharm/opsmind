import { Activity } from "lucide-react";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-background px-4">
      <div className="w-full max-w-sm">
        <div className="mb-6 flex items-center justify-center gap-2">
          <div className="flex h-8 w-8 items-center justify-center rounded-md bg-gradient-to-br from-primary to-violet text-white">
            <Activity className="size-4" />
          </div>
          <span className="text-lg font-semibold tracking-tight">OpsMind</span>
        </div>
        {children}
        <p className="mt-6 text-center text-xs text-muted-foreground">Authorized infrastructure monitoring only.</p>
      </div>
    </div>
  );
}
