"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { CheckSquare, ChevronDown, ChevronUp, Plus, Trash2, X } from "lucide-react";
import { toast } from "sonner";

import { ConfirmModal } from "@/components/confirm-modal";
import { roleBelow, useOrg } from "@/components/org-context";
import { PageHeader } from "@/components/page-header";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { useKeyboard } from "@/hooks/use-keyboard";
import type { Contact, Member, Task } from "@/lib/api";

// ── helpers ────────────────────────────────────────────────────────────────

function formatDue(iso: string | null): string {
  if (!iso) return "No due date";
  const d = new Date(iso);
  const now = new Date();
  const todayStart = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const tomorrowStart = new Date(todayStart.getTime() + 86_400_000);
  const time = d.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", hour12: false });
  if (d >= todayStart && d < tomorrowStart) return `Today, ${time}`;
  if (d >= tomorrowStart && d < new Date(tomorrowStart.getTime() + 86_400_000))
    return `Tomorrow, ${time}`;
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short" }) + `, ${time}`;
}

function isOverdue(iso: string | null): boolean {
  if (!iso) return false;
  return new Date(iso) < new Date();
}

function priorityOrder(p: string): number {
  return p === "high" ? 0 : 1;
}

function toLocalDate(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

function toLocalTime(iso: string | null): string {
  if (!iso) return "";
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

function combineDatetime(date: string, time: string): string | null {
  if (!date) return null;
  return new Date(`${date}T${time || "00:00"}`).toISOString();
}

// ── types ──────────────────────────────────────────────────────────────────

type Filters = { status: string; priority: string; assigned_to: string; due: "" | "today" };
type SortField = "due_at" | "priority";
type SortDir = "asc" | "desc";

// ── filter bar ─────────────────────────────────────────────────────────────

function FilterBar({
  filters,
  members,
  meId,
  search,
  onSearch,
  onChange,
}: {
  filters: Filters;
  members: Member[];
  meId: string;
  search: string;
  onSearch: (v: string) => void;
  onChange: (f: Partial<Filters>) => void;
}) {
  const hasActive =
    filters.status || filters.priority || filters.assigned_to || filters.due || search;
  const sel =
    "rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring";
  return (
    <div className="flex flex-wrap items-center gap-2 border-b px-4 py-3">
      <input
        type="search"
        placeholder="Search tasks…"
        value={search}
        onChange={(e) => onSearch(e.target.value)}
        className="rounded-md border border-input bg-background px-3 py-1.5 text-sm focus:outline-none focus:ring-1 focus:ring-ring"
        aria-label="Search tasks"
      />
      <select
        className={sel}
        value={filters.status}
        onChange={(e) => onChange({ status: e.target.value })}
      >
        <option value="">All statuses</option>
        <option value="open">Open</option>
        <option value="in_progress">In progress</option>
        <option value="completed">Completed</option>
      </select>
      <select
        className={sel}
        value={filters.priority}
        onChange={(e) => onChange({ priority: e.target.value })}
      >
        <option value="">All priorities</option>
        <option value="high">High</option>
        <option value="normal">Normal</option>
      </select>
      <select
        className={sel}
        value={filters.assigned_to}
        onChange={(e) => onChange({ assigned_to: e.target.value })}
      >
        <option value="">All assignees</option>
        {members.map((m) => (
          <option key={m.id} value={m.user_id}>
            {m.full_name}
          </option>
        ))}
      </select>
      {meId && (
        <button
          onClick={() =>
            onChange({ assigned_to: filters.assigned_to === meId ? "" : meId })
          }
          className={`rounded-full border px-3 py-1 text-xs transition-colors ${
            filters.assigned_to === meId
              ? "border-primary bg-primary/10 text-primary"
              : "border-input text-muted-foreground hover:text-foreground"
          }`}
          aria-pressed={filters.assigned_to === meId}
        >
          My queue
        </button>
      )}
      <button
        onClick={() => onChange({ due: filters.due === "today" ? "" : "today" })}
        className={`rounded-full border px-3 py-1 text-xs transition-colors ${
          filters.due === "today"
            ? "border-primary bg-primary/10 text-primary"
            : "border-input text-muted-foreground hover:text-foreground"
        }`}
        aria-pressed={filters.due === "today"}
      >
        Due today + overdue
      </button>
      {hasActive && (
        <button
          onClick={() => { onChange({ status: "", priority: "", assigned_to: "", due: "" }); onSearch(""); }}
          className="flex items-center gap-1 text-xs text-muted-foreground hover:text-foreground"
        >
          <X className="h-3 w-3" /> Clear
        </button>
      )}
    </div>
  );
}

// ── skeleton rows ──────────────────────────────────────────────────────────

function SkeletonRows({ n }: { n: number }) {
  return (
    <>
      {Array.from({ length: n }).map((_, i) => (
        <tr key={i} className="border-b">
          <td className="w-10 px-4 py-3">
            <div className="h-4 w-4 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-52 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-24 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-24 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-4 w-28 animate-pulse rounded bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-5 w-14 animate-pulse rounded-full bg-muted" />
          </td>
          <td className="px-4 py-3">
            <div className="h-5 w-16 animate-pulse rounded-full bg-muted" />
          </td>
          <td className="w-10 px-4 py-3" />
        </tr>
      ))}
    </>
  );
}

// ── bulk action bar ────────────────────────────────────────────────────────

function BulkActionBar({
  count,
  onComplete,
  onClear,
  loading,
}: {
  count: number;
  onComplete: () => void;
  onClear: () => void;
  loading: boolean;
}) {
  return (
    <div className="fixed bottom-6 left-1/2 z-40 flex -translate-x-1/2 items-center gap-3 rounded-xl border bg-background px-5 py-3 shadow-lg">
      <CheckSquare className="h-4 w-4 text-muted-foreground" />
      <span className="text-sm font-medium">
        {count} task{count !== 1 ? "s" : ""} selected
      </span>
      <Button size="sm" onClick={onComplete} disabled={loading}>
        {loading ? "Completing…" : "Mark complete"}
      </Button>
      <button
        onClick={onClear}
        className="text-sm text-muted-foreground hover:text-foreground"
      >
        Clear
      </button>
    </div>
  );
}

// ── sort header ────────────────────────────────────────────────────────────

function SortTh({
  field,
  label,
  sort,
  onSort,
}: {
  field: SortField;
  label: string;
  sort: { field: SortField | null; dir: SortDir };
  onSort: (f: SortField) => void;
}) {
  const active = sort.field === field;
  return (
    <th
      className="cursor-pointer select-none px-4 py-3 font-medium"
      onClick={() => onSort(field)}
    >
      <span className="flex items-center gap-1">
        {label}
        {active ? (
          sort.dir === "asc" ? (
            <ChevronUp className="h-3 w-3" />
          ) : (
            <ChevronDown className="h-3 w-3" />
          )
        ) : (
          <ChevronDown className="h-3 w-3 opacity-30" />
        )}
      </span>
    </th>
  );
}

// ── task modal (create + edit) ─────────────────────────────────────────────

function TaskModal({
  task,
  members,
  contacts,
  onClose,
  onSaved,
  onCreated,
}: {
  task?: Task;
  members: Member[];
  contacts: Contact[];
  onClose: () => void;
  onSaved?: (t: Task) => void;
  onCreated?: (t: Task) => void;
}) {
  const isEdit = !!task;
  // Agents claim (unassigned → me) or release (me → unassigned); arbitrary
  // reassignment is supervisor+ (server-enforced; this mirrors it).
  const { role, userId } = useOrg();
  const canReassign = !roleBelow(role, "supervisor");
  const [title, setTitle] = useState(task?.title ?? "");
  const [status, setStatus] = useState(task?.status ?? "open");
  const [priority, setPriority] = useState(task?.priority ?? "normal");
  const [dueDate, setDueDate] = useState(toLocalDate(task?.due_at ?? null));
  const [dueTime, setDueTime] = useState(toLocalTime(task?.due_at ?? null));
  const [assignedTo, setAssignedTo] = useState(task?.assigned_to_user_id ?? "");
  const [contactId, setContactId] = useState(task?.contact_id ?? "");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!title.trim()) {
      setError("Title is required");
      return;
    }
    setSaving(true);
    setError("");
    try {
      const body: Record<string, unknown> = {
        title: title.trim(),
        priority,
        due_at: combineDatetime(dueDate, dueTime),
        assigned_to_user_id: assignedTo || null,
        contact_id: contactId || null,
        ...(isEdit ? { status } : {}),
      };
      const url = isEdit ? `/api/tasks/${task!.id}` : "/api/tasks";
      const method = isEdit ? "PATCH" : "POST";
      const res = await fetch(url, {
        method,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(await res.text());
      const saved: Task = await res.json();
      if (isEdit) onSaved?.(saved);
      else onCreated?.(saved);
      onClose();
    } catch {
      setError("Save failed — please try again");
    } finally {
      setSaving(false);
    }
  }

  const sel =
    "w-full rounded-md border border-input bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-ring";
  const inp =
    "w-full rounded-md border border-input bg-background px-3 py-2 text-sm placeholder:text-muted-foreground focus:outline-none focus:ring-1 focus:ring-ring";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="w-full max-w-md rounded-xl border bg-background p-6 shadow-xl">
        <h2 className="mb-4 text-base font-semibold">{isEdit ? "Edit task" : "New task"}</h2>
        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-sm font-medium">Title</label>
            <input
              className={inp}
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Task title"
              autoFocus
            />
          </div>
          <div className={`grid gap-3 ${isEdit ? "grid-cols-3" : "grid-cols-2"}`}>
            {isEdit && (
              <div>
                <label className="mb-1.5 block text-sm font-medium">Status</label>
                <select
                  className={sel}
                  value={status}
                  onChange={(e) => setStatus(e.target.value)}
                >
                  <option value="open">Open</option>
                  <option value="in_progress">In progress</option>
                  <option value="completed">Completed</option>
                  <option value="cancelled">Cancelled</option>
                </select>
              </div>
            )}
            <div>
              <label className="mb-1.5 block text-sm font-medium">Priority</label>
              <select
                className={sel}
                value={priority}
                onChange={(e) => setPriority(e.target.value)}
              >
                <option value="normal">Normal</option>
                <option value="high">High</option>
              </select>
            </div>
            <div className="space-y-1.5">
              <label className="block text-sm font-medium">Due date</label>
              <input
                type="date"
                className={inp}
                value={dueDate}
                onChange={(e) => setDueDate(e.target.value)}
              />
              <input
                type="time"
                className={inp}
                value={dueTime}
                onChange={(e) => setDueTime(e.target.value)}
                placeholder="Time (optional)"
              />
            </div>
          </div>
          <div>
            <label className="mb-1.5 block text-sm font-medium">Assignee</label>
            {canReassign ? (
              <select
                className={sel}
                value={assignedTo}
                onChange={(e) => setAssignedTo(e.target.value)}
              >
                <option value="">Unassigned</option>
                {members.map((m) => (
                  <option key={m.id} value={m.user_id}>
                    {m.full_name}
                  </option>
                ))}
              </select>
            ) : (
              <select
                className={sel}
                value={assignedTo}
                onChange={(e) => setAssignedTo(e.target.value)}
              >
                <option value="">Unassigned</option>
                {userId && <option value={userId}>Me</option>}
              </select>
            )}
          </div>
          <div>
            <label className="mb-1.5 block text-sm font-medium">Contact</label>
            <select
              className={sel}
              value={contactId}
              onChange={(e) => setContactId(e.target.value)}
            >
              <option value="">No contact</option>
              {contacts.map((c) => (
                <option key={c.id} value={c.id}>
                  {c.display_name}
                </option>
              ))}
            </select>
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <Button type="button" variant="outline" onClick={onClose} disabled={saving}>
              Cancel
            </Button>
            <Button type="submit" disabled={saving}>
              {saving ? "Saving…" : isEdit ? "Save changes" : "Create task"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

// ── main component ─────────────────────────────────────────────────────────

export function TasksClient({
  initialTasks,
  initialCursor = null,
  members,
  contacts,
  initialDue = "",
}: {
  initialTasks: Task[];
  initialCursor?: string | null;
  members: Member[];
  contacts: Contact[];
  initialDue?: "" | "today";
}) {
  const { role } = useOrg();
  const canDelete = !roleBelow(role, "supervisor");
  const [tasks, setTasks] = useState<Task[]>(initialTasks);
  const [loading, setLoading] = useState(false);
  // Keyset "Load more": cursor for the next page (null = no more), seeded from
  // the server-rendered first page's X-Next-Cursor.
  const [nextCursor, setNextCursor] = useState<string | null>(initialCursor);
  const [loadingMore, setLoadingMore] = useState(false);
  const [search, setSearch] = useState("");
  // Current user id powers the "My queue" chip (assigned-to-me shortcut).
  const [meId, setMeId] = useState("");
  useEffect(() => {
    fetch("/api/auth/me")
      .then((r) => (r.ok ? r.json() : null))
      .then((me) => setMeId(me?.user_id ?? ""))
      .catch(() => {});
  }, []);
  const [filters, setFilters] = useState<Filters>({
    status: "",
    priority: "",
    assigned_to: "",
    due: initialDue,
  });
  // Overdue-first by default: agents open this page to answer "what's next?",
  // so earliest due date (overdue) leads and undated tasks sink to the bottom.
  const [sort, setSort] = useState<{ field: SortField | null; dir: SortDir }>({
    field: "due_at",
    dir: "asc",
  });
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [editTask, setEditTask] = useState<Task | null>(null);
  const [newTaskOpen, setNewTaskOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<Task | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [bulkLoading, setBulkLoading] = useState(false);
  const [confirmBulkComplete, setConfirmBulkComplete] = useState(false);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);

  // Sorted + searched display list (client-side)
  const searchLower = search.toLowerCase();
  const endOfToday = new Date();
  endOfToday.setHours(23, 59, 59, 999);
  const displayTasks = [...tasks].filter((t) =>
    !searchLower || t.title.toLowerCase().includes(searchLower),
  ).filter((t) =>
    filters.due !== "today" ||
    (t.status !== "completed" && t.due_at !== null && new Date(t.due_at) <= endOfToday),
  ).sort((a, b) => {
    if (!sort.field) return 0;
    if (sort.field === "priority") {
      const diff = priorityOrder(a.priority) - priorityOrder(b.priority);
      return sort.dir === "asc" ? diff : -diff;
    }
    const ta = a.due_at ? new Date(a.due_at).getTime() : Infinity;
    const tb = b.due_at ? new Date(b.due_at).getTime() : Infinity;
    const diff = ta - tb;
    return sort.dir === "asc" ? diff : -diff;
  });

  // Debounced server fetch on filter change
  useEffect(() => {
    if (debounceRef.current) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(async () => {
      const hasFilters = filters.status || filters.priority || filters.assigned_to;
      if (!hasFilters) {
        setTasks(initialTasks);
        setNextCursor(initialCursor);
        return;
      }
      setLoading(true);
      try {
        const qs = new URLSearchParams();
        if (filters.status) qs.set("status", filters.status);
        if (filters.priority) qs.set("priority", filters.priority);
        if (filters.assigned_to) qs.set("assigned_to", filters.assigned_to);
        const res = await fetch(`/api/tasks?${qs}`);
        if (res.ok) {
          setTasks(await res.json());
          setNextCursor(res.headers.get("X-Next-Cursor"));
        } else {
          toast.error("Failed to load tasks");
        }
      } catch {
        toast.error("Could not reach server");
      } finally {
        setLoading(false);
      }
    }, 300);
    return () => {
      if (debounceRef.current) clearTimeout(debounceRef.current);
    };
  }, [filters, initialTasks, initialCursor]);

  // Append the next keyset page for the current filter view.
  async function loadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const qs = new URLSearchParams();
      if (filters.status) qs.set("status", filters.status);
      if (filters.priority) qs.set("priority", filters.priority);
      if (filters.assigned_to) qs.set("assigned_to", filters.assigned_to);
      qs.set("after", nextCursor);
      const res = await fetch(`/api/tasks?${qs}`);
      if (res.ok) {
        const more = (await res.json()) as Task[];
        // Dedupe guard against cursor-boundary shifts under concurrent edits.
        setTasks((prev) => {
          const seen = new Set(prev.map((t) => t.id));
          return [...prev, ...more.filter((t) => !seen.has(t.id))];
        });
        setNextCursor(res.headers.get("X-Next-Cursor"));
      }
    } finally {
      setLoadingMore(false);
    }
  }

  // Clear selection when list changes
  useEffect(() => {
    setSelected(new Set());
  }, [tasks]);

  function handleFilterChange(partial: Partial<Filters>) {
    setFilters((prev) => ({ ...prev, ...partial }));
  }

  function handleSort(field: SortField) {
    setSort((prev) =>
      prev.field === field
        ? { field, dir: prev.dir === "asc" ? "desc" : "asc" }
        : { field, dir: "asc" },
    );
  }

  function toggleSelect(id: string) {
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  }

  function toggleSelectAll() {
    setSelected((prev) =>
      prev.size === displayTasks.length ? new Set() : new Set(displayTasks.map((t) => t.id)),
    );
  }

  async function handleBulkComplete() {
    if (!selected.size) return;
    setBulkLoading(true);
    try {
      await Promise.all(
        [...selected].map((id) =>
          fetch(`/api/tasks/${id}`, {
            method: "PATCH",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({ status: "completed" }),
          }),
        ),
      );
      setTasks((prev) =>
        prev.map((t) => (selected.has(t.id) ? { ...t, status: "completed" } : t)),
      );
      toast.success(`${selected.size} task${selected.size !== 1 ? "s" : ""} marked complete`);
    } catch {
      toast.error("Some updates failed");
    } finally {
      setBulkLoading(false);
      setSelected(new Set());
    }
  }

  async function confirmDelete() {
    if (!deleteTarget) return;
    setDeleting(true);
    try {
      const res = await fetch(`/api/tasks/${deleteTarget.id}`, { method: "DELETE" });
      if (!res.ok) throw new Error();
      setTasks((prev) => prev.filter((t) => t.id !== deleteTarget.id));
      toast.success("Task deleted");
    } catch {
      toast.error("Delete failed");
    } finally {
      setDeleting(false);
      setDeleteTarget(null);
    }
  }

  function handleSaved(updated: Task) {
    setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)));
    toast.success("Task saved");
  }

  function handleCreated(created: Task) {
    setTasks((prev) => [created, ...prev]);
    toast.success("Task created");
  }

  const allSelected = displayTasks.length > 0 && selected.size === displayTasks.length;
  const contactMap = new Map(contacts.map((c) => [c.id, c.display_name]));
  const memberMap = new Map(members.map((m) => [m.user_id, m.full_name]));
  const noModalOpen = !editTask && !newTaskOpen && !deleteTarget;

  useKeyboard(
    {
      n: () => setNewTaskOpen(true),
      N: () => setNewTaskOpen(true),
      Escape: () => {
        setEditTask(null);
        setNewTaskOpen(false);
        setDeleteTarget(null);
      },
    },
    noModalOpen || !editTask,
  );

  return (
    <>
      <PageHeader
        title="Tasks"
        description="Follow-up work tracked with its own lifecycle, owner, priority, and due date."
        action={{ label: "New task", icon: Plus, onClick: () => setNewTaskOpen(true) }}
      />

      <Card>
        <CardHeader>
          <CardTitle>Task queue</CardTitle>
        </CardHeader>

        <FilterBar
          filters={filters}
          members={members}
          meId={meId}
          search={search}
          onSearch={setSearch}
          onChange={handleFilterChange}
        />

        <CardContent className="overflow-x-auto p-0">
          {loading ? (
            <table className="w-full min-w-[760px] text-sm">
              <tbody>
                <SkeletonRows n={6} />
              </tbody>
            </table>
          ) : displayTasks.length === 0 ? (
            <div className="flex flex-col items-center gap-3 py-16 text-center">
              <p className="text-sm font-medium text-muted-foreground">No tasks found</p>
              <p className="text-xs text-muted-foreground">
                {filters.status || filters.priority || filters.assigned_to || search
                  ? "Try adjusting your search or filters"
                  : "Create the first task to get started"}
              </p>
              {!filters.status && !filters.priority && !filters.assigned_to && !search && (
                <Button size="sm" onClick={() => setNewTaskOpen(true)}>
                  <Plus className="mr-1 h-4 w-4" /> New task
                </Button>
              )}
            </div>
          ) : (
            <table className="w-full min-w-[760px] text-sm">
              <thead className="border-b bg-muted/60 text-left text-xs uppercase text-muted-foreground">
                <tr>
                  <th className="w-10 px-4 py-3">
                    <input
                      type="checkbox"
                      checked={allSelected}
                      onChange={toggleSelectAll}
                      className="cursor-pointer"
                    />
                  </th>
                  <th className="px-4 py-3 font-medium">Task</th>
                  <th className="px-4 py-3 font-medium">Contact</th>
                  <th className="px-4 py-3 font-medium">Assignee</th>
                  <SortTh field="due_at" label="Due" sort={sort} onSort={handleSort} />
                  <SortTh field="priority" label="Priority" sort={sort} onSort={handleSort} />
                  <th className="px-4 py-3 font-medium">Status</th>
                  <th className="w-10 px-4 py-3" />
                </tr>
              </thead>
              <tbody className="divide-y">
                {displayTasks.map((task) => {
                  const overdue = task.status !== "completed" && isOverdue(task.due_at);
                  return (
                    <tr
                      key={task.id}
                      className={`cursor-pointer transition-colors hover:bg-muted/40 ${
                        selected.has(task.id)
                          ? "bg-blue-50 dark:bg-blue-950/20"
                          : overdue
                            ? "bg-red-50 dark:bg-red-950/10"
                            : ""
                      }`}
                      onClick={() => setEditTask(task)}
                    >
                      <td
                        className="w-10 px-4 py-3"
                        onClick={(e) => {
                          e.stopPropagation();
                          toggleSelect(task.id);
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={selected.has(task.id)}
                          onChange={() => toggleSelect(task.id)}
                          className="cursor-pointer"
                          onClick={(e) => e.stopPropagation()}
                        />
                      </td>
                      <td className="px-4 py-3 font-medium">
                        <span
                          className={
                            task.status === "completed"
                              ? "text-muted-foreground line-through"
                              : ""
                          }
                        >
                          {task.title}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {task.contact_id
                          ? (task.contact_display_name ?? contactMap.get(task.contact_id) ?? "Unknown contact")
                          : "—"}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        {task.assigned_to_user_id
                          ? (memberMap.get(task.assigned_to_user_id) ?? "Unknown")
                          : "Unassigned"}
                      </td>
                      <td
                        className={`px-4 py-3 ${overdue ? "font-medium text-red-600" : "text-muted-foreground"}`}
                      >
                        {formatDue(task.due_at)}
                      </td>
                      <td className="px-4 py-3">
                        <Badge tone={task.priority === "high" ? "rose" : "slate"}>
                          {task.priority}
                        </Badge>
                      </td>
                      <td className="px-4 py-3">
                        <Badge
                          tone={
                            task.status === "open"
                              ? "orange"
                              : task.status === "completed"
                                ? "emerald"
                                : "cyan"
                          }
                        >
                          {task.status}
                        </Badge>
                      </td>
                      <td
                        className="px-4 py-3"
                        onClick={(e) => {
                          e.stopPropagation();
                          if (canDelete) setDeleteTarget(task);
                        }}
                      >
                        {canDelete && (
                          <button className="text-muted-foreground transition-colors hover:text-red-600">
                            <Trash2 className="h-4 w-4" />
                          </button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          {nextCursor && (
            <div className="border-t p-3 text-center">
              <Button
                size="sm"
                variant="outline"
                onClick={() => void loadMore()}
                disabled={loadingMore}
              >
                {loadingMore ? "Loading…" : "Load more"}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {selected.size > 0 && (
        <BulkActionBar
          count={selected.size}
          onComplete={() => setConfirmBulkComplete(true)}
          onClear={() => setSelected(new Set())}
          loading={bulkLoading}
        />
      )}

      {(editTask || newTaskOpen) && (
        <TaskModal
          task={editTask ?? undefined}
          members={members}
          contacts={contacts}
          onClose={() => {
            setEditTask(null);
            setNewTaskOpen(false);
          }}
          onSaved={handleSaved}
          onCreated={handleCreated}
        />
      )}

      <ConfirmModal
        open={!!deleteTarget}
        heading="Delete task?"
        body={
          deleteTarget ? (
            <>
              <span className="font-medium text-foreground">&quot;{deleteTarget.title}&quot;</span> will
              be permanently deleted.
            </>
          ) : null
        }
        onCancel={() => setDeleteTarget(null)}
        onConfirm={confirmDelete}
        busy={deleting}
      />

      <ConfirmModal
        open={confirmBulkComplete}
        heading={`Mark ${selected.size} task${selected.size !== 1 ? "s" : ""} complete?`}
        body="The selected tasks will be marked complete. You can reopen them individually if needed."
        confirmLabel="Mark complete"
        variant="warning"
        onCancel={() => setConfirmBulkComplete(false)}
        onConfirm={() => {
          setConfirmBulkComplete(false);
          void handleBulkComplete();
        }}
        busy={bulkLoading}
      />
    </>
  );
}
