"use client";

import Link from "next/link";
import { useParams, usePathname, useRouter } from "next/navigation";
import { Monitors } from "./Monitors";
import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import {
  BarChart3,
  ClipboardList,
  History,
  Home,
  Keyboard,
  LayoutGrid,
  Lightbulb,
  MessageSquare,
  MoreHorizontal,
  Plus,
  Search,
  Trash2,
  type LucideIcon,
} from "lucide-react";
import { APP_NAME, USE_MOCK } from "@/config";
import { api, ApiError, type ProjectSummary } from "@/lib/api";
import { cn } from "@/lib/cn";
import { isBusy, ProjectProvider, useProject } from "@/lib/project";
import { Button, IconButton } from "@/components/ui/Button";
import { CountPill, StagePill } from "@/components/ui/Pill";
import { ThemeToggle } from "@/components/ui/ThemeToggle";
import { useAuthSession } from "@/components/auth/AuthBridges";
import { ToastProvider, useToast } from "./Toast";
import { Kbd } from "./parts";

type NavItem = { href: string; label: string; icon: LucideIcon; exact?: boolean; count?: number; soon?: boolean };

function useNav() {
  const project = useProject();
  const base: NavItem[] = [
    { href: "/app", label: "Home", icon: Home, exact: true },
    { href: "/app/new", label: "New analysis", icon: Plus, exact: true },
  ];
  if (!project) return { base, projectItems: [] as NavItem[] };
  const p = `/app/p/${project.id}`;
  const open = project.status?.stage === "needs_answers" ? project.project?.questions_open ?? 0 : 0;
  const projectItems: NavItem[] = [
    { href: p, label: "Overview", icon: LayoutGrid, exact: true },
    { href: `${p}/questions`, label: "Questions", icon: ClipboardList, count: open },
    { href: `${p}/insights`, label: "Insights", icon: Lightbulb },
    { href: `${p}/dashboard`, label: "Dashboard", icon: BarChart3 },
    { href: `${p}/ask`, label: "Ask your data", icon: MessageSquare },
    { href: `${p}/changes`, label: "Changes", icon: History },
  ];
  return { base, projectItems };
}

function isActive(pathname: string, item: NavItem) {
  return item.exact ? pathname === item.href : pathname === item.href || pathname.startsWith(`${item.href}/`);
}

const TITLES: Record<string, string> = {
  questions: "Questions",
  insights: "Insights",
  dashboard: "Dashboard",
  changes: "Changes",
  ask: "Ask your data",
};

function pageTitle(pathname: string) {
  if (pathname === "/app") return "Your projects";
  if (pathname === "/app/new") return "New analysis";
  const last = pathname.split("/").pop() ?? "";
  return TITLES[last] ?? "Overview";
}

/* ----------------------------------------------------------- sidebar */

function Logo({ compact }: { compact?: boolean }) {
  return (
    <Link href="/app" className="flex items-center gap-2.5 rounded-full px-1 py-1" aria-label={`${APP_NAME} home`}>
      <span aria-hidden className="inline-flex size-9 shrink-0 items-center justify-center rounded-[12px] bg-ink text-on-ink">
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none">
          <rect x="2" y="9" width="3" height="5" rx="1" fill="currentColor" />
          <rect x="6.5" y="5" width="3" height="9" rx="1" fill="currentColor" />
          <rect x="11" y="2" width="3" height="12" rx="1" fill="currentColor" opacity="0.55" />
        </svg>
      </span>
      {!compact && <span className="text-h4 font-semibold tracking-[-0.02em] max-[1099px]:hidden">{APP_NAME}</span>}
    </Link>
  );
}

function SoonTag({ className }: { className?: string }) {
  return (
    <span className={cn("rounded-full border border-line px-2 py-0.5 text-meta font-medium text-fg-3", className)}>Soon</span>
  );
}

function SideLink({ item, pathname }: { item: NavItem; pathname: string }) {
  const active = isActive(pathname, item);
  const Icon = item.icon;
  return (
    <Link
      href={item.href}
      aria-current={active ? "page" : undefined}
      title={item.label}
      className={cn(
        "relative flex h-11 items-center gap-3 rounded-full px-3.5 text-ui font-medium",
        "transition-[background-color,color,transform] duration-[160ms] ease-[var(--ease)] active:scale-[0.98]",
        "max-[1099px]:justify-center max-[1099px]:px-0",
        active
          ? "bg-surface text-fg shadow-[0_1px_2px_rgba(0,0,0,0.06),0_0_0_1px_var(--line)]"
          : "text-fg-2 hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] hover:text-fg",
      )}
    >
      <Icon aria-hidden size={18} strokeWidth={1.6} className="shrink-0" />
      <span className="truncate max-[1099px]:sr-only">{item.label}</span>
      {item.soon && <SoonTag className="ml-auto max-[1099px]:hidden" />}
      {!!item.count && (
        <CountPill className="ml-auto max-[1099px]:absolute max-[1099px]:top-0.5 max-[1099px]:right-1.5">
          {item.count}
          <span className="sr-only"> open</span>
        </CountPill>
      )}
    </Link>
  );
}

function useHealth() {
  const demo = useAuthSession().kind === "demo" || USE_MOCK;
  const [state, setState] = useState<"demo" | "checking" | "ok" | "down">(demo ? "demo" : "checking");
  useEffect(() => {
    if (demo) return;
    api
      .health()
      .then(() => setState("ok"))
      .catch(() => setState("down"));
  }, []);
  return state;
}

function HealthDot() {
  const h = useHealth();
  const text = { demo: "Demo data", checking: "Connecting…", ok: "Backend connected", down: "Backend offline" }[h];
  return (
    <p className="flex items-center gap-2 px-3.5 text-meta text-fg-2 max-[1099px]:justify-center max-[1099px]:px-0" title={text}>
      <span
        aria-hidden
        className={cn(
          "size-2 shrink-0 rounded-full",
          h === "ok" && "bg-up",
          h === "down" && "bg-down",
          (h === "demo" || h === "checking") && "bg-fg-3",
        )}
      />
      <span className="max-[1099px]:sr-only">{text}</span>
    </p>
  );
}

function useDismiss(open: boolean, close: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDown = (e: PointerEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) close();
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && close();
    document.addEventListener("pointerdown", onDown);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [open, close]);
  return ref;
}

function AccountMenu() {
  const [open, setOpen] = useState(false);
  const session = useAuthSession();
  const user = session.user ?? { name: "You", detail: "Local workspace", initial: "Y" };
  const ref = useDismiss(open, () => setOpen(false));
  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        title="Account"
        className="flex h-11 w-full items-center gap-3 rounded-full px-1.5 text-left transition-colors duration-[160ms] hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] max-[1099px]:justify-center"
      >
        <span aria-hidden className="inline-flex size-8 shrink-0 items-center justify-center rounded-full bg-ink text-meta font-semibold text-on-ink">
          {user.initial}
        </span>
        <span className="min-w-0 max-[1099px]:sr-only">
          <span className="block truncate text-ui font-medium text-fg">{user.name}</span>
          <span className="block truncate text-meta text-fg-2">{user.detail}</span>
        </span>
      </button>
      {open && (
        <div role="menu" className="menu surface shadow-[0_0_0_1px_var(--line),0_20px_50px_-16px_rgba(0,0,0,0.35)] absolute bottom-[calc(100%+8px)] left-0 z-30 w-60 rounded-[18px] p-1.5">
          <Link role="menuitem" href="/styleguide" className="flex h-10 items-center rounded-[12px] px-3 text-ui text-fg hover:bg-surface">
            Styleguide
          </Link>
          {session.kind === "demo" && (
            <button
              role="menuitem"
              type="button"
              onClick={() => window.location.assign("/app")}
              className="flex h-10 w-full items-center rounded-[12px] px-3 text-left text-ui text-fg hover:bg-surface"
            >
              Restart the demo
            </button>
          )}
          <button
            role="menuitem"
            type="button"
            onClick={() => void session.signOut()}
            className="flex h-10 w-full items-center rounded-[12px] px-3 text-left text-ui text-fg hover:bg-surface"
          >
            {session.kind === "demo" ? "Leave the demo" : "Sign out"}
          </button>
        </div>
      )}
    </div>
  );
}

function Sidebar() {
  const pathname = usePathname();
  const { base, projectItems } = useNav();
  const project = useProject();
  return (
    <aside className="glass sticky top-6 z-20 hidden h-[calc(100dvh-48px)] w-64 shrink-0 flex-col gap-6 rounded-shell p-4 md:flex max-[1099px]:w-[76px] max-[1099px]:px-3">
      <div className="px-1 pt-1">
        <Logo />
      </div>
      <nav aria-label="Main" className="flex min-h-0 flex-1 flex-col gap-6 overflow-y-auto">
        <ul className="flex flex-col gap-1">
          {base.map((i) => (
            <li key={i.href}>
              <SideLink item={i} pathname={pathname} />
            </li>
          ))}
        </ul>
        {projectItems.length > 0 && (
          <div>
            <p className="mb-2 truncate px-3.5 text-meta font-medium text-fg-3 max-[1099px]:sr-only">
              {project?.project?.name ?? "This project"}
            </p>
            <span aria-hidden className="mx-auto mb-2 hidden h-px w-8 bg-line max-[1099px]:block" />
            <ul className="flex flex-col gap-1">
              {projectItems.map((i) => (
                <li key={i.href}>
                  <SideLink item={i} pathname={pathname} />
                </li>
              ))}
            </ul>
          </div>
        )}
      </nav>
      <div className="flex flex-col gap-3">
        <HealthDot />
        <div className="flex items-center gap-2 max-[1099px]:flex-col">
          <ThemeToggle />
          <div className="min-w-0 flex-1 max-[1099px]:w-full">
            <AccountMenu />
          </div>
        </div>
      </div>
    </aside>
  );
}

/* ------------------------------------------------------------ top bar */

function ShortcutsButton() {
  const [open, setOpen] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));
  return (
    <div ref={ref} className="relative max-md:hidden">
      <IconButton label="Keyboard shortcuts" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        <Keyboard size={18} strokeWidth={1.5} />
      </IconButton>
      {open && (
        <div role="dialog" aria-label="Keyboard shortcuts" className="menu surface shadow-[0_0_0_1px_var(--line),0_20px_50px_-16px_rgba(0,0,0,0.35)] absolute top-[calc(100%+8px)] right-0 z-30 w-72 rounded-[18px] p-4">
          <p className="mb-3 text-ui font-semibold text-fg">Keyboard shortcuts</p>
          <dl className="grid grid-cols-[auto_1fr] items-center gap-x-4 gap-y-2.5 text-ui text-fg-2">
            <dt className="flex gap-1">
              <Kbd>1</Kbd>–<Kbd>4</Kbd>
            </dt>
            <dd>Pick an answer</dd>
            <dt>
              <Kbd>Enter</Kbd>
            </dt>
            <dd>Save and go to the next question</dd>
            <dt>
              <Kbd>Esc</Kbd>
            </dt>
            <dd>Close a panel or menu</dd>
            <dt>
              <Kbd>/</Kbd>
            </dt>
            <dd>Search your projects</dd>
            <dt>
              <Kbd>Tab</Kbd>
            </dt>
            <dd>Move between controls</dd>
          </dl>
        </div>
      )}
    </div>
  );
}

/** Top-bar search: finds a project by name or file name and opens it. Press "/" to focus. */
function ProjectSearch() {
  const router = useRouter();
  const listId = useId();
  const inputRef = useRef<HTMLInputElement>(null);
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [projects, setProjects] = useState<ProjectSummary[] | null>(null);
  const [failed, setFailed] = useState(false);
  const ref = useDismiss(open, () => setOpen(false));

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      const typing = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
      if (e.key === "/" && !typing && !e.metaKey && !e.ctrlKey && !e.altKey) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  function load() {
    setOpen(true);
    setFailed(false);
    api
      .listProjects()
      .then((r) => setProjects(r.projects))
      .catch(() => setFailed(true));
  }

  const q = query.trim().toLowerCase();
  const matches = (projects ?? [])
    .filter((p) => !q || p.name.toLowerCase().includes(q) || p.filename.toLowerCase().includes(q))
    .slice(0, 6);
  const show = open && (q !== "" || matches.length > 0 || failed);

  function go(p: ProjectSummary) {
    setOpen(false);
    setQuery("");
    inputRef.current?.blur();
    router.push(`/app/p/${p.project_id}`);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
      if (matches.length) setActive((a) => (a + (e.key === "ArrowDown" ? 1 : matches.length - 1)) % matches.length);
    } else if (e.key === "Enter" && matches[active]) {
      e.preventDefault();
      go(matches[active]);
    }
  }

  return (
    <div ref={ref} className="relative w-56 max-lg:hidden">
      <label className="glass flex h-10 items-center gap-2 rounded-full px-4 text-ui text-fg-2">
        <Search aria-hidden size={16} strokeWidth={1.5} />
        <span className="sr-only">Search your projects</span>
        <input
          ref={inputRef}
          type="search"
          role="combobox"
          aria-expanded={show}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-activedescendant={show && matches[active] ? `${listId}-${active}` : undefined}
          placeholder="Search projects"
          value={query}
          onFocus={load}
          onChange={(e) => {
            setQuery(e.target.value);
            setActive(0);
            setOpen(true);
          }}
          onKeyDown={onKeyDown}
          className="w-full min-w-0 bg-transparent text-fg placeholder:text-fg-3 focus-visible:outline-none"
        />
      </label>
      {show && (
        <div className="menu surface shadow-[0_0_0_1px_var(--line),0_20px_50px_-16px_rgba(0,0,0,0.35)] absolute top-[calc(100%+8px)] right-0 z-30 w-80 rounded-[18px] p-1.5">
          {failed ? (
            <p className="px-3 py-2.5 text-ui text-fg-2">Couldn&apos;t load your projects. Try again in a moment.</p>
          ) : projects === null ? (
            <p className="px-3 py-2.5 text-ui text-fg-2">Loading your projects…</p>
          ) : matches.length === 0 ? (
            <p className="px-3 py-2.5 text-ui text-fg-2">No projects match “{query.trim()}”.</p>
          ) : (
            <ul id={listId} role="listbox" aria-label="Projects">
              {matches.map((p, i) => (
                <li
                  key={p.project_id}
                  id={`${listId}-${i}`}
                  role="option"
                  aria-selected={i === active}
                  onPointerDown={(e) => e.preventDefault()}
                  onClick={() => go(p)}
                  onPointerEnter={() => setActive(i)}
                  className={cn(
                    "flex cursor-pointer items-center gap-3 rounded-[12px] px-3 py-2.5",
                    i === active && "bg-[color-mix(in_srgb,var(--text)_6%,transparent)]",
                  )}
                >
                  <span className="min-w-0 flex-1">
                    <span className="block truncate text-ui font-medium text-fg">{p.name}</span>
                    {p.filename && <span className="block truncate text-meta text-fg-2">{p.filename}</span>}
                  </span>
                  <StagePill stage={p.stage} />
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

/** Project actions next to the project name. Today: delete the project for good. */
function ProjectMenu({ id, name, busy }: { id: string; name: string; busy: boolean }) {
  const [open, setOpen] = useState(false);
  const [confirming, setConfirming] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const ref = useDismiss(open, () => setOpen(false));
  const dialog = useRef<HTMLDialogElement>(null);
  const router = useRouter();
  const toast = useToast();
  const titleId = useId();

  useEffect(() => {
    const d = dialog.current;
    if (!d) return;
    if (confirming && !d.open) d.showModal();
    if (!confirming && d.open) d.close();
  }, [confirming]);

  function ask() {
    setOpen(false);
    setError(null);
    setConfirming(true);
  }

  async function remove() {
    setDeleting(true);
    setError(null);
    try {
      await api.deleteProject(id);
      setConfirming(false);
      toast.show(`Deleted “${name}”.`);
      router.push("/app");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : "Couldn't delete the project. Please try again.");
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div ref={ref} className="relative">
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label="Project options"
        title="Project options"
        onClick={() => setOpen((o) => !o)}
        className="relative inline-flex size-8 items-center justify-center rounded-full text-fg-2 transition-colors duration-[160ms] after:absolute after:-inset-1.5 after:content-[''] hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] hover:text-fg"
      >
        <MoreHorizontal aria-hidden size={18} strokeWidth={1.75} />
      </button>
      {open && (
        <div role="menu" className="menu surface shadow-[0_0_0_1px_var(--line),0_20px_50px_-16px_rgba(0,0,0,0.35)] absolute top-[calc(100%+6px)] left-0 z-30 w-60 rounded-[18px] p-1.5">
          <button
            role="menuitem"
            type="button"
            disabled={busy}
            onClick={ask}
            title={busy ? "Wait until the current step finishes" : undefined}
            className="flex h-10 w-full items-center gap-2.5 rounded-[12px] px-3 text-left text-ui text-fg hover:bg-[color-mix(in_srgb,var(--text)_6%,transparent)] disabled:pointer-events-none disabled:opacity-45"
          >
            <Trash2 aria-hidden size={16} strokeWidth={1.75} />
            Delete project&hellip;
          </button>
        </div>
      )}
      <dialog
        ref={dialog}
        aria-labelledby={titleId}
        onCancel={(e) => {
          if (deleting) e.preventDefault();
          else setConfirming(false);
        }}
        onClose={() => setConfirming(false)}
        className="surface m-auto w-[min(440px,calc(100vw-32px))] rounded-card p-6 text-fg shadow-[0_0_0_1px_var(--line),0_30px_80px_-20px_rgba(0,0,0,0.45)] backdrop:bg-black/40"
      >
        <h2 id={titleId} className="text-h3 font-semibold">
          Delete &ldquo;{name}&rdquo;?
        </h2>
        <p className="mt-2 text-body text-fg-2">
          This removes the uploaded file, every cleaned version, your answers and the insights from the
          server. It can&rsquo;t be undone.
        </p>
        {error && (
          <p role="alert" className="mt-3 text-ui text-fg">
            {error}
          </p>
        )}
        <div className="mt-6 flex flex-wrap justify-end gap-2">
          <Button variant="secondary" onClick={() => setConfirming(false)} disabled={deleting} autoFocus>
            Keep project
          </Button>
          <Button onClick={() => void remove()} disabled={deleting} aria-busy={deleting}>
            {deleting ? "Deleting…" : "Delete for good"}
          </Button>
        </div>
      </dialog>
    </div>
  );
}

function TopBar() {
  const pathname = usePathname();
  const project = useProject();
  return (
    <header className="flex flex-wrap items-center gap-x-6 gap-y-3 px-8 pt-7 pb-6 max-md:px-5 max-md:pt-5">
      <div className="min-w-0 flex-1">
        <h1 className="truncate text-[clamp(28px,3vw,40px)] leading-[1.1] font-semibold tracking-[-0.025em] text-fg">
          {pageTitle(pathname)}
        </h1>
        {project && (
          <div className="mt-2 flex min-w-0 items-center gap-2.5">
            <span className="truncate text-ui text-fg-2">{project.project?.name ?? " "}</span>
            {project.status && <StagePill stage={project.status.stage} />}
            {project.project && (
              <ProjectMenu id={project.id} name={project.project.name} busy={isBusy(project.status?.stage)} />
            )}
          </div>
        )}
      </div>
      <div className="flex items-center gap-2">
        <ProjectSearch />
        <ShortcutsButton />
        <Link
          href="/app/new"
          aria-label="New analysis"
          title="New analysis"
          className="inline-flex size-10 items-center justify-center rounded-full bg-ink text-on-ink transition-[opacity,transform] duration-[160ms] hover:opacity-90 active:scale-[0.97]"
        >
          <Plus size={18} strokeWidth={1.75} />
        </Link>
      </div>
    </header>
  );
}

/* ----------------------------------------------------- mobile tab bar */

function MobileTabs() {
  const pathname = usePathname();
  const { base, projectItems } = useNav();
  const [more, setMore] = useState(false);
  const ref = useDismiss(more, () => setMore(false));

  const primary = projectItems.length
    ? [base[0], ...projectItems.filter((i) => ["Questions", "Insights", "Dashboard"].includes(i.label))]
    : base;
  const rest = projectItems.length
    ? [...projectItems.filter((i) => !["Questions", "Insights", "Dashboard"].includes(i.label)), base[1]]
    : [];

  useEffect(() => setMore(false), [pathname]);

  return (
    <nav aria-label="Main" className="glass bg-[color-mix(in_srgb,var(--surface)_88%,transparent)] fixed inset-x-3 bottom-3 z-30 rounded-full p-1.5 md:hidden">
      <ul className="flex items-center justify-between">
        {primary.map((item) => {
          const active = isActive(pathname, item);
          const Icon = item.icon;
          return (
            <li key={item.href} className="flex-1">
              <Link
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex h-14 flex-col items-center justify-center gap-0.5 rounded-full text-[11px] font-medium transition-colors duration-[160ms]",
                  active ? "bg-ink text-on-ink" : "text-fg-2",
                )}
              >
                <Icon aria-hidden size={18} strokeWidth={1.6} />
                {item.label === "New analysis" ? "New" : item.label}
                {!!item.count && (
                  <CountPill className={cn("absolute top-1 right-[18%]", active && "bg-on-ink text-ink")}>{item.count}</CountPill>
                )}
              </Link>
            </li>
          );
        })}
        {rest.length > 0 && (
          <li className="relative flex-1">
            <div ref={ref}>
              <button
                type="button"
                aria-haspopup="menu"
                aria-expanded={more}
                onClick={() => setMore((m) => !m)}
                className={cn(
                  "flex h-14 w-full flex-col items-center justify-center gap-0.5 rounded-full text-[11px] font-medium text-fg-2",
                  rest.some((i) => isActive(pathname, i)) && "text-fg",
                )}
              >
                <MoreHorizontal aria-hidden size={18} strokeWidth={1.6} />
                More
              </button>
              {more && (
                <div role="menu" className="menu surface shadow-[0_0_0_1px_var(--line),0_20px_50px_-16px_rgba(0,0,0,0.35)] absolute right-0 bottom-[calc(100%+12px)] w-56 rounded-[20px] p-1.5">
                  {rest.map((i) => {
                    const Icon = i.icon;
                    return (
                      <Link
                        key={i.href}
                        role="menuitem"
                        href={i.href}
                        aria-current={isActive(pathname, i) ? "page" : undefined}
                        className="flex h-11 items-center gap-3 rounded-[14px] px-3 text-ui text-fg hover:bg-surface aria-[current=page]:bg-surface aria-[current=page]:font-semibold"
                      >
                        <Icon aria-hidden size={18} strokeWidth={1.6} />
                        {i.label}
                        {i.soon && <SoonTag className="ml-auto" />}
                      </Link>
                    );
                  })}
                  <div className="mt-1 flex items-center justify-between border-t border-line px-3 pt-2 pb-1">
                    <span className="text-meta text-fg-2">Theme</span>
                    <ThemeToggle />
                  </div>
                </div>
              )}
            </div>
          </li>
        )}
        {rest.length === 0 && (
          <li className="flex flex-1 justify-center">
            <ThemeToggle />
          </li>
        )}
      </ul>
    </nav>
  );
}

/* -------------------------------------------------------------- shell */

function Frame({ children }: { children: ReactNode }) {
  return (
    <div className="flex min-h-dvh gap-6 p-6 max-md:p-3 max-md:pb-24">
      <a
        href="#main"
        className="sr-only focus:not-sr-only focus:fixed focus:top-3 focus:left-3 focus:z-50 focus:rounded-full focus:bg-ink focus:px-4 focus:py-2 focus:text-on-ink"
      >
        Skip to content
      </a>
      <Sidebar />
      <main id="main" className="glass flex min-w-0 flex-1 flex-col rounded-shell">
        <TopBar />
        <Monitors/>
        <div className="flex-1 px-8 pb-10 max-md:px-5 max-md:pb-8">{children}</div>
      </main>
      <MobileTabs />
    </div>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  const params = useParams<{ id?: string }>();
  const id = typeof params?.id === "string" ? params.id : undefined;
  return (
    <ToastProvider>
      {id ? (
        <ProjectProvider key={id} id={id}>
          <Frame>{children}</Frame>
        </ProjectProvider>
      ) : (
        <Frame>{children}</Frame>
      )}
    </ToastProvider>
  );
}
