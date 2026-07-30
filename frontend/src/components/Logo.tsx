import { cn } from "@/lib/utils";

export function Logo({ className, size = 32 }: { className?: string; size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 40 40"
      fill="none"
      className={cn("shrink-0", className)}
      aria-hidden
    >
      <rect width="40" height="40" rx="11" fill="url(#nirmol-g)" />
      {/* Three arrows forming the closed loop of a tracked waste chain. */}
      <path
        d="M20 9.5l4.2 5.6h-2.9v4.1h-2.6v-4.1h-2.9L20 9.5z"
        fill="white"
        fillOpacity="0.95"
      />
      <path
        d="M28.9 24.6l-6.7 1.9 1.5-2.5-3.6-2.1 1.3-2.2 3.6 2.1 1.5-2.5 2.4 5.3z"
        fill="white"
        fillOpacity="0.8"
      />
      <path
        d="M11.1 24.6l2.4-5.3 1.5 2.5 3.6-2.1 1.3 2.2-3.6 2.1 1.5 2.5-6.7-1.9z"
        fill="white"
        fillOpacity="0.65"
      />
      <circle cx="20" cy="20" r="1.9" fill="white" fillOpacity="0.35" />
      <defs>
        <linearGradient id="nirmol-g" x1="0" y1="0" x2="40" y2="40">
          <stop stopColor="#1CB56C" />
          <stop offset="1" stopColor="#0D4C33" />
        </linearGradient>
      </defs>
    </svg>
  );
}

export function Wordmark({ className }: { className?: string }) {
  return (
    <span className={cn("flex items-center gap-2.5", className)}>
      <Logo size={30} />
      <span className="flex flex-col leading-none">
        <span className="text-[15px] font-extrabold tracking-tight">Nirmol</span>
        <span className="mt-0.5 text-[9px] font-semibold uppercase tracking-[0.14em] text-muted">
          New Dhaka
        </span>
      </span>
    </span>
  );
}
