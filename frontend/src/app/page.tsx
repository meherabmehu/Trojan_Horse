"use client";

import { useRouter } from "next/navigation";
import { useEffect } from "react";

import { HOME_FOR, session } from "@/lib/api";

/** Route each visitor to the workspace that matches their role. */
export default function IndexPage() {
  const router = useRouter();

  useEffect(() => {
    const user = session.user;
    router.replace(user ? HOME_FOR[user.role] : "/login");
  }, [router]);

  return (
    <div className="grid min-h-screen place-items-center">
      <div className="h-8 w-8 animate-spin rounded-full border-2 border-brand-500 border-t-transparent" />
    </div>
  );
}
