import Link from "next/link";

import { Wordmark } from "@/components/Logo";

export default function NotFound() {
  return (
    <div className="grid min-h-screen place-items-center p-6 text-center">
      <div>
        <Wordmark className="mb-8 justify-center" />
        <p className="text-6xl font-extrabold tracking-tight text-brand-600">404</p>
        <h1 className="mt-3 text-lg font-bold">This page took a wrong turn</h1>
        <p className="mt-1.5 text-sm text-muted">
          The route you followed does not exist in this workspace.
        </p>
        <Link href="/" className="btn-primary mt-6">
          Back to my dashboard
        </Link>
      </div>
    </div>
  );
}
