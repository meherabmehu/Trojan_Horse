"use client";

import { redirect } from "next/navigation";

/** Dispatch is driven from the command centre, where the ranked list lives. */
export default function LandfillDispatchRedirect() {
  redirect("/landfill");
}
