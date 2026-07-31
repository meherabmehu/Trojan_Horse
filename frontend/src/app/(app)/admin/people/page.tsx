"use client";

import { Plus, UserCog, Users } from "lucide-react";
import { useState } from "react";

import {
  Card,
  CardHeader,
  Chip,
  EmptyState,
  Modal,
  Skeleton,
  Spinner,
  useToast,
} from "@/components/ui";
import { useApi, useMutation } from "@/hooks/useApi";
import { ROLE_LABEL, type Role, api } from "@/lib/api";
import { initials, pct } from "@/lib/utils";

interface Person {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  role: Role;
  is_active: boolean;
  trust_score: number;
}

const ROLES: Role[] = [
  "ADMIN",
  "AREA_HEAD",
  "STS_MANAGER",
  "LANDFILL_MANAGER",
  "VAN_DRIVER",
  "HOUSE_OWNER",
];

export default function PeoplePage() {
  const [role, setRole] = useState<string>("");
  const [q, setQ] = useState("");
  const [creating, setCreating] = useState(false);

  const params = new URLSearchParams({ limit: "200" });
  if (role) params.set("role", role);
  if (q) params.set("q", q);

  const people = useApi<Person[]>(`/users?${params}`, { deps: [role, q] });
  const areas = useApi<{ id: string; code: string; name: string }[]>("/areas");

  return (
    <div className="space-y-5">
      <Card>
        <CardHeader
          title="People"
          subtitle="Staff accounts and residents across the city"
          icon={<Users className="h-4 w-4" />}
          action={
            <button onClick={() => setCreating(true)} className="btn-primary btn-sm">
              <Plus className="h-3.5 w-3.5" />
              Add staff
            </button>
          }
        />
        <div className="flex flex-wrap gap-2 border-b p-4">
          <input
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Search by name or email…"
            className="input max-w-xs"
            aria-label="Search people"
          />
          <select
            value={role}
            onChange={(e) => setRole(e.target.value)}
            className="input max-w-[13rem]"
            aria-label="Filter by role"
          >
            <option value="">All roles</option>
            {ROLES.map((r) => (
              <option key={r} value={r}>
                {ROLE_LABEL[r]}
              </option>
            ))}
          </select>
        </div>

        {people.loading && !people.data ? (
          <div className="space-y-2 p-5">
            {[0, 1, 2, 3].map((i) => (
              <Skeleton key={i} className="h-12" />
            ))}
          </div>
        ) : people.data?.length ? (
          <ul className="scroll-thin max-h-[34rem] divide-y overflow-y-auto">
            {people.data.map((p) => (
              <li key={p.id} className="flex items-center gap-3 px-5 py-3">
                <div className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-brand-600 text-[10px] font-bold text-white">
                  {initials(p.full_name)}
                </div>
                <div className="min-w-0 flex-1">
                  <p className="truncate text-sm font-semibold">{p.full_name}</p>
                  <p className="truncate text-xs text-muted">{p.email}</p>
                </div>
                <Chip className="surface-2 shrink-0 text-muted ring-transparent">
                  {ROLE_LABEL[p.role]}
                </Chip>
                {p.role === "VAN_DRIVER" && (
                  <span
                    className={`shrink-0 text-xs font-bold tabular-nums ${p.trust_score >= 95 ? "text-brand-600 dark:text-brand-400" : p.trust_score >= 85 ? "text-signal-medium" : "text-signal-critical"}`}
                  >
                    {pct(p.trust_score)}
                  </span>
                )}
                {!p.is_active && (
                  <Chip className="bg-red-50 text-red-700 ring-red-600/25 dark:bg-red-500/10 dark:text-red-300 dark:ring-red-400/25">
                    Inactive
                  </Chip>
                )}
              </li>
            ))}
          </ul>
        ) : (
          <EmptyState icon={<Users className="h-5 w-5" />} title="No accounts match that filter" />
        )}
      </Card>

      {creating && (
        <CreateStaffModal
          areas={areas.data ?? []}
          onClose={() => setCreating(false)}
          onDone={() => {
            setCreating(false);
            people.refresh();
          }}
        />
      )}
    </div>
  );
}

function CreateStaffModal({
  areas,
  onClose,
  onDone,
}: {
  areas: { id: string; code: string; name: string }[];
  onClose: () => void;
  onDone: () => void;
}) {
  const [form, setForm] = useState({
    full_name: "",
    email: "",
    password: "",
    phone: "",
    role: "VAN_DRIVER" as Role,
    area_id: "",
  });
  const toast = useToast();
  const set = (k: string, v: string) => setForm((f) => ({ ...f, [k]: v }));

  const submit = useMutation(async () => {
    await api.post("/users", {
      full_name: form.full_name,
      email: form.email,
      password: form.password,
      phone: form.phone || null,
      role: form.role,
      area_id: form.area_id || null,
    });
    toast.push({ kind: "success", title: "Account created" });
    onDone();
  });

  return (
    <Modal
      open
      onClose={onClose}
      title="Add a staff account"
      description="Only administrators can provision accounts with an operational role."
      footer={
        <>
          <button onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <button onClick={() => submit.mutate()} disabled={submit.pending} className="btn-primary">
            {submit.pending ? <Spinner /> : "Create account"}
          </button>
        </>
      }
    >
      <div className="space-y-4">
        <div>
          <label className="label">Full name</label>
          <input value={form.full_name} onChange={(e) => set("full_name", e.target.value)} className="input" />
        </div>
        <div>
          <label className="label">Email</label>
          <input
            type="email"
            value={form.email}
            onChange={(e) => set("email", e.target.value)}
            className="input"
            placeholder="name@nirmol.gov.bd"
          />
        </div>
        <div>
          <label className="label">Temporary password</label>
          <input
            value={form.password}
            onChange={(e) => set("password", e.target.value)}
            className="input"
            placeholder="At least 8 characters, mixing letters and numbers"
          />
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="label">Role</label>
            <select
              value={form.role}
              onChange={(e) => set("role", e.target.value)}
              className="input"
            >
              {ROLES.filter((r) => r !== "ADMIN").map((r) => (
                <option key={r} value={r}>
                  {ROLE_LABEL[r]}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="label">Area</label>
            <select value={form.area_id} onChange={(e) => set("area_id", e.target.value)} className="input">
              <option value="">None</option>
              {areas.map((a) => (
                <option key={a.id} value={a.id}>
                  {a.code} — {a.name}
                </option>
              ))}
            </select>
          </div>
        </div>

        {submit.error && (
          <p className="rounded-xl bg-red-50 px-3.5 py-2.5 text-xs font-medium text-red-700 dark:bg-red-500/10 dark:text-red-300">
            {submit.error.message}
          </p>
        )}
      </div>
    </Modal>
  );
}
