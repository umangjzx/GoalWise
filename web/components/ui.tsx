"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { inr } from "@/lib/format";
import { AlertTriangleIcon, InfoIcon } from "./Icons";

export const focusRing =
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-blue-600 focus-visible:ring-offset-1";

export function Card({
  title,
  subtitle,
  children,
  className = "",
  id,
  action,
  icon,
}: {
  title?: string;
  subtitle?: string;
  children: ReactNode;
  className?: string;
  id?: string;
  action?: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <section
      id={id}
      className={`min-w-0 scroll-mt-20 rounded-2xl border border-slate-200/90 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.03),0_4px_14px_rgba(15,23,42,0.03)] sm:p-6 ${className}`}
    >
      {(title || action) && (
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            {icon && (
              <div className="mt-0.5 flex size-8 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-700 ring-1 ring-blue-100">
                {icon}
              </div>
            )}
            <div>
              {title && <h2 className="text-base font-semibold tracking-tight text-slate-900 sm:text-lg">{title}</h2>}
              {subtitle && <p className="mt-0.5 text-sm text-slate-600">{subtitle}</p>}
            </div>
          </div>
          {action}
        </div>
      )}
      <div className={title || action ? "mt-4" : ""}>{children}</div>
    </section>
  );
}

const STAT_TONES = {
  slate: "border-slate-200/80 bg-slate-50/70",
  blue: "border-blue-200/70 bg-blue-50/50",
  green: "border-emerald-200/70 bg-emerald-50/50",
  amber: "border-amber-200/70 bg-amber-50/50",
  violet: "border-violet-200/70 bg-violet-50/50",
} as const;

export function Stat({
  label,
  value,
  hint,
  tone = "slate",
}: {
  label: string;
  value: string;
  hint?: string;
  tone?: keyof typeof STAT_TONES;
}) {
  return (
    <div className={`rounded-xl border px-4 py-3.5 transition-colors ${STAT_TONES[tone]}`}>
      <div className="text-[11px] font-semibold uppercase tracking-wider text-slate-500">{label}</div>
      <div className="mt-1 text-xl font-bold tracking-tight tabular-nums text-slate-900 sm:text-2xl">{value}</div>
      {hint && <div className="mt-0.5 text-xs text-slate-600">{hint}</div>}
    </div>
  );
}

export function Notice({
  kind = "info",
  children,
  title,
  action,
}: {
  kind?: "info" | "warn" | "error" | "success";
  children: ReactNode;
  title?: string;
  action?: ReactNode;
}) {
  const style = {
    info: "border-sky-200 bg-sky-50/80 text-sky-950",
    warn: "border-amber-300/80 bg-amber-50/90 text-amber-950",
    error: "border-red-300 bg-red-50/90 text-red-950",
    success: "border-emerald-300/80 bg-emerald-50/80 text-emerald-950",
  }[kind];
  const Icon = kind === "warn" || kind === "error" ? AlertTriangleIcon : InfoIcon;
  return (
    <div
      role={kind === "error" ? "alert" : "note"}
      className={`flex items-start justify-between gap-3 whitespace-pre-line rounded-xl border px-4 py-3 text-sm ${style}`}
    >
      <div className="flex items-start gap-2.5">
        <Icon className="mt-0.5 size-4 shrink-0 opacity-80" />
        <div>
          {title && <div className="mb-0.5 font-semibold">{title}</div>}
          <div>{children}</div>
        </div>
      </div>
      {action && <div className="shrink-0">{action}</div>}
    </div>
  );
}

const TONES = {
  green: "bg-emerald-50 text-emerald-800 ring-1 ring-emerald-200/80",
  amber: "bg-amber-50 text-amber-900 ring-1 ring-amber-200/80",
  red: "bg-red-50 text-red-800 ring-1 ring-red-200/80",
  blue: "bg-blue-50 text-blue-800 ring-1 ring-blue-200/80",
  violet: "bg-violet-50 text-violet-800 ring-1 ring-violet-200/80",
  slate: "bg-slate-100 text-slate-700 ring-1 ring-slate-200/80",
} as const;

export function Chip({ tone = "slate", children }: { tone?: keyof typeof TONES; children: ReactNode }) {
  return (
    <span className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-semibold ${TONES[tone]}`}>
      {children}
    </span>
  );
}

/** A small "?" that opens a plain-language explanation (click, tap or keyboard; Esc closes). */
export function HelpTip({ label, children }: { label: string; children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  const ref = useRef<HTMLSpanElement>(null);
  useEffect(() => {
    if (!open) return;
    const onDoc = (e: MouseEvent) => {
      if (!ref.current?.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDoc);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDoc);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  return (
    <span ref={ref} className="relative ml-1 inline-block align-middle">
      <button
        type="button"
        aria-label={`What is ${label}?`}
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen((o) => !o)}
        className={`inline-flex size-4 items-center justify-center rounded-full border border-slate-300 bg-slate-50 text-[10px] font-bold leading-none text-slate-600 transition-colors hover:border-blue-400 hover:bg-blue-50 hover:text-blue-700 ${focusRing}`}
      >
        ?
      </button>
      {open && (
        <span
          id={id}
          role="note"
          className="absolute left-1/2 top-6 z-40 block w-72 -translate-x-1/2 rounded-xl border border-slate-200 bg-white p-3.5 text-left text-xs font-normal normal-case leading-5 tracking-normal text-slate-700 shadow-xl ring-1 ring-slate-950/5"
        >
          {children}
        </span>
      )}
    </span>
  );
}

function FieldShell({
  id,
  label,
  help,
  hint,
  error,
  children,
  className = "",
  rightLabel,
}: {
  id: string;
  label: string;
  help?: ReactNode;
  hint?: string;
  error?: string;
  children: ReactNode;
  className?: string;
  rightLabel?: ReactNode;
}) {
  return (
    <div className={`text-sm ${className}`}>
      <div className="flex items-baseline justify-between gap-2">
        <div>
          <label htmlFor={id} className="font-medium text-slate-800">
            {label}
          </label>
          {help}
        </div>
        {rightLabel && <span className="shrink-0 text-xs font-semibold tabular-nums text-blue-700">{rightLabel}</span>}
      </div>
      <div className="mt-1.5">{children}</div>
      {error ? (
        <p id={`${id}-msg`} className="mt-1 text-xs font-medium text-red-700">
          {error}
        </p>
      ) : hint ? (
        <p id={`${id}-msg`} className="mt-1 text-xs text-slate-500">
          {hint}
        </p>
      ) : null}
    </div>
  );
}

const inputCls = (error?: string) =>
  `w-full rounded-lg border bg-white px-3 py-2 text-sm text-slate-900 shadow-xs transition-colors placeholder:text-slate-400 ${
    error
      ? "border-red-400 focus:border-red-500 focus:ring-2 focus:ring-red-500/20"
      : "border-slate-300 hover:border-slate-400 focus:border-blue-500 focus:ring-2 focus:ring-blue-500/15"
  } focus:outline-none`;

/** Number input that keeps its own text while typing and only commits valid numbers. */
export function NumField({
  label,
  value,
  onChange,
  step = "any",
  min,
  max,
  hint,
  suffix,
  scale = 1,
  error,
  help,
  className,
  field,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  step?: string;
  min?: number;
  max?: number;
  hint?: string;
  suffix?: string;
  scale?: number;
  error?: string;
  help?: ReactNode;
  className?: string;
  field?: string;
}) {
  const id = useId();
  const shown = Number.isFinite(value) ? String(+(value * scale).toPrecision(12)) : "";
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <FieldShell id={id} label={label} help={help} hint={hint} error={error} className={className}>
      <div className="flex items-center gap-2">
        <input
          id={id}
          type="number"
          inputMode="decimal"
          step={step}
          value={draft ?? shown}
          data-field={field}
          min={min === undefined ? undefined : min * scale}
          max={max === undefined ? undefined : max * scale}
          aria-invalid={!!error}
          aria-describedby={error || hint ? `${id}-msg` : undefined}
          onFocus={() => setDraft(shown)}
          onBlur={() => setDraft(null)}
          onChange={(e) => {
            setDraft(e.target.value);
            const v = parseFloat(e.target.value);
            onChange(Number.isFinite(v) ? v / scale : NaN);
          }}
          className={`${inputCls(error)} tabular-nums`}
        />
        {suffix && (
          <span className="shrink-0 rounded-md bg-slate-100 px-2 py-2 text-xs font-medium text-slate-600">
            {suffix}
          </span>
        )}
      </div>
    </FieldShell>
  );
}

/** Rupee amounts: digits are grouped the Indian way (12,50,000) when you leave the field, with a lakh/crore read-out. */
export function MoneyField({
  label,
  value,
  onChange,
  error,
  help,
  hint,
  className,
  field,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  error?: string;
  help?: ReactNode;
  hint?: string;
  className?: string;
  field?: string;
}) {
  const id = useId();
  const grouped = Number.isFinite(value) ? Math.round(value).toLocaleString("en-IN") : "";
  const [draft, setDraft] = useState<string | null>(null);
  return (
    <FieldShell
      id={id}
      label={label}
      help={help}
      error={error}
      hint={hint ?? (Number.isFinite(value) && value > 0 ? inr(value) : undefined)}
      className={className}
    >
      <div className="relative">
        <span
          aria-hidden
          className="pointer-events-none absolute left-3 top-1/2 -translate-y-1/2 text-sm font-medium text-slate-400"
        >
          ₹
        </span>
        <input
          id={id}
          type="text"
          inputMode="numeric"
          autoComplete="off"
          value={draft ?? grouped}
          data-field={field}
          aria-invalid={!!error}
          aria-describedby={error || hint || value > 0 ? `${id}-msg` : undefined}
          onFocus={(e) => {
            setDraft(Number.isFinite(value) ? String(Math.round(value)) : "");
            requestAnimationFrame(() => e.target.select());
          }}
          onBlur={() => setDraft(null)}
          onChange={(e) => {
            const digits = e.target.value.replace(/[^\d]/g, "");
            setDraft(digits);
            onChange(digits === "" ? NaN : parseInt(digits, 10));
          }}
          className={`${inputCls(error)} pl-7 tabular-nums`}
        />
      </div>
    </FieldShell>
  );
}

/** Smooth interactive slider with live value badge. */
export function RangeField({
  label,
  value,
  onChange,
  min,
  max,
  step = 1,
  formatValue,
  hint,
  help,
  className,
}: {
  label: string;
  value: number;
  onChange: (v: number) => void;
  min: number;
  max: number;
  step?: number;
  formatValue?: (v: number) => string;
  hint?: string;
  help?: ReactNode;
  className?: string;
}) {
  const id = useId();
  const display = formatValue ? formatValue(value) : String(value);
  return (
    <FieldShell id={id} label={label} help={help} hint={hint} rightLabel={display} className={className}>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={Number.isFinite(value) ? value : min}
        onChange={(e) => onChange(parseFloat(e.target.value))}
        className={`mt-1 block w-full ${focusRing}`}
      />
      <div className="mt-1 flex justify-between text-[11px] text-slate-400" aria-hidden>
        <span>{formatValue ? formatValue(min) : min}</span>
        <span>{formatValue ? formatValue(max) : max}</span>
      </div>
    </FieldShell>
  );
}

export function TextField({
  label,
  value,
  onChange,
  error,
  maxLength = 60,
  className,
  field,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  error?: string;
  maxLength?: number;
  className?: string;
  field?: string;
}) {
  const id = useId();
  return (
    <FieldShell id={id} label={label} error={error} className={className}>
      <input
        id={id}
        value={value}
        maxLength={maxLength}
        data-field={field}
        aria-invalid={!!error}
        aria-describedby={error ? `${id}-msg` : undefined}
        onChange={(e) => onChange(e.target.value)}
        className={inputCls(error)}
      />
    </FieldShell>
  );
}

export function SelectField({
  label,
  value,
  onChange,
  options,
  className,
  help,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  options: { value: string; label: string }[];
  className?: string;
  help?: ReactNode;
}) {
  const id = useId();
  return (
    <FieldShell id={id} label={label} className={className} help={help}>
      <select id={id} value={value} onChange={(e) => onChange(e.target.value)} className={inputCls()}>
        {options.map((o) => (
          <option key={o.value} value={o.value}>
            {o.label}
          </option>
        ))}
      </select>
    </FieldShell>
  );
}

export function SegmentedControl<T extends string>({
  label,
  value,
  onChange,
  options,
}: {
  label: string;
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex flex-wrap rounded-xl bg-slate-100 p-1 ring-1 ring-slate-200/80">
      {options.map((o) => {
        const active = o.value === value;
        return (
          <button
            key={o.value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => onChange(o.value)}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all sm:text-sm ${focusRing} ${
              active ? "bg-white text-slate-900 shadow-xs" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            {o.label}
          </button>
        );
      })}
    </div>
  );
}

export function Button({
  children,
  variant = "secondary",
  className = "",
  ...rest
}: {
  children: ReactNode;
  variant?: "primary" | "secondary" | "ghost" | "danger";
} & React.ButtonHTMLAttributes<HTMLButtonElement>) {
  const v = {
    primary:
      "bg-blue-600 text-white shadow-sm hover:bg-blue-700 active:bg-blue-800 disabled:bg-slate-300 disabled:text-slate-500",
    secondary:
      "border border-slate-300 bg-white text-slate-800 shadow-xs hover:bg-slate-50 hover:border-slate-400 disabled:opacity-50",
    ghost: "text-slate-700 hover:bg-slate-100 hover:text-slate-900 disabled:opacity-50",
    danger: "text-red-700 hover:bg-red-50 disabled:text-slate-400 disabled:hover:bg-transparent",
  }[variant];
  return (
    <button
      type="button"
      {...rest}
      className={`inline-flex items-center justify-center gap-1.5 rounded-xl px-4 py-2 text-sm font-semibold transition-all disabled:cursor-not-allowed ${v} ${focusRing} ${className}`}
    >
      {children}
    </button>
  );
}

export function Th({ children, align = "left" }: { children: ReactNode; align?: "left" | "right" }) {
  return (
    <th
      scope="col"
      className={`whitespace-nowrap bg-slate-50/90 px-3.5 py-2.5 text-[11px] font-semibold uppercase tracking-wider text-slate-600 ${
        align === "right" ? "text-right" : "text-left"
      }`}
    >
      {children}
    </th>
  );
}

export function Td({
  children,
  align = "left",
  strong = false,
}: {
  children: ReactNode;
  align?: "left" | "right";
  strong?: boolean;
}) {
  return (
    <td
      className={`whitespace-nowrap px-3.5 py-2.5 text-sm ${
        strong ? "font-semibold text-slate-900" : "text-slate-700"
      } ${align === "right" ? "text-right tabular-nums" : ""}`}
    >
      {children}
    </td>
  );
}

export function Table({ children, caption }: { children: ReactNode; caption?: string }) {
  return (
    <div
      className="overflow-x-auto rounded-xl border border-slate-200/80"
      tabIndex={0}
      role="region"
      aria-label={caption ?? "table"}
    >
      <table className="min-w-full divide-y divide-slate-200">
        {caption && <caption className="sr-only">{caption}</caption>}
        {children}
      </table>
    </div>
  );
}
