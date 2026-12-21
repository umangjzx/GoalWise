"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { stageHandoff } from "@/lib/flow";
import { inr } from "@/lib/format";
import { ShieldCheckIcon } from "./Icons";
import { Button, Card, Chip, MoneyField } from "./ui";

function Check({ label, value, onChange }: { label: string; value: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-start gap-2.5 rounded-xl border border-slate-200/80 bg-slate-50/50 p-3 text-sm text-slate-800 transition hover:bg-slate-50">
      <input
        type="checkbox"
        checked={value}
        onChange={(e) => onChange(e.target.checked)}
        className="mt-0.5 size-4 rounded accent-blue-600"
      />
      <span>{label}</span>
    </label>
  );
}

/** "Am I ready to invest?" Runs entirely in the browser; nothing is sent or stored. */
export default function ReadyChecklist() {
  const router = useRouter();
  const [expenses, setExpenses] = useState(30_000);
  const [cash, setCash] = useState(60_000);
  const [badDebt, setBadDebt] = useState(false);
  const [health, setHealth] = useState(false);
  const [dependants, setDependants] = useState(false);
  const [term, setTerm] = useState(false);

  const months = expenses > 0 && Number.isFinite(cash) ? cash / expenses : NaN;
  const target = Number.isFinite(expenses) ? expenses * 6 : NaN;
  const todo: string[] = [];
  if (!(months >= 3))
    todo.push(`Build an emergency fund of 3–6 months of expenses (${inr(expenses * 3)} to ${inr(target)}) in a savings account or liquid fund.`);
  if (badDebt) todo.push("Pay off high-interest debt first (credit cards and personal loans cost far more than investments earn).");
  if (!health) todo.push("Get health insurance so a hospital bill never forces you to sell investments at a bad time.");
  if (dependants && !term) todo.push("If anyone depends on your income, consider pure term life insurance (not an endowment/ULIP).");

  const totalChecks = dependants ? 4 : 3;
  const passed =
    (months >= 3 ? 1 : 0) + (!badDebt ? 1 : 0) + (health ? 1 : 0) + (dependants ? (term ? 1 : 0) : 0);
  const ready = todo.length === 0;

  return (
    <Card
      title="Am I ready to invest?"
      subtitle="Interactive readiness check — runs 100% locally in your browser."
      icon={<ShieldCheckIcon className="size-4" />}
      action={
        <Chip tone={ready ? "green" : "amber"}>
          {passed} / {totalChecks} checks passed
        </Chip>
      }
    >
      <div className="grid gap-4 sm:grid-cols-2">
        <MoneyField label="Monthly essential expenses" value={expenses} onChange={setExpenses} />
        <MoneyField
          label="Liquid cash for emergencies"
          value={cash}
          onChange={setCash}
          hint={Number.isFinite(months) ? `Covers ~${months.toFixed(1)} months of expenses` : undefined}
        />
      </div>
      <div className="mt-4 grid gap-2.5 sm:grid-cols-2">
        <Check label="I have credit card debt or a high-interest personal loan." value={badDebt} onChange={setBadDebt} />
        <Check label="I have adequate health insurance." value={health} onChange={setHealth} />
        <Check label="Someone depends financially on my income." value={dependants} onChange={setDependants} />
        {dependants && <Check label="I have pure term life insurance." value={term} onChange={setTerm} />}
      </div>
      <div
        className={`mt-4 rounded-xl border p-4 text-sm ${
          ready ? "border-emerald-200 bg-emerald-50/70 text-emerald-950" : "border-amber-200 bg-amber-50/70 text-amber-950"
        }`}
        role="status"
      >
        {ready ? (
          <p className="flex flex-wrap items-center gap-2">
            <Chip tone="green">Foundation ready</Chip>
            <span>Your safety net is in place. Keep money needed within 3 years in safe debt/liquid options, and longer goals in diversified funds.</span>
          </p>
        ) : (
          <>
            <p className="font-semibold">Priority actions before aggressive investing:</p>
            <ul className="mt-2 list-disc space-y-1 pl-5">
              {todo.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
          </>
        )}
      </div>
      <div className="mt-3 flex flex-wrap items-center justify-between gap-2">
        <span className="text-xs text-slate-500">Rules of thumb only — adapt to your income stability and dependants.</span>
        {Number.isFinite(expenses) && expenses > 0 && (
          <Button
            variant="secondary"
            className="!px-3 !py-1.5 !text-xs"
            onClick={() => {
              stageHandoff({
                kind: "set_emergency",
                source: "Readiness Checklist",
                summary: `Set ${inr(expenses)}/mo expenses and 6-month emergency reserve (${inr(expenses * 6)})`,
                monthlyExpenses: expenses,
                emergencyMonths: 6,
              });
              router.push("/plan?handoff=1");
            }}
          >
            Apply 6-mo emergency fund to Full Plan →
          </Button>
        )}
      </div>
    </Card>
  );
}
