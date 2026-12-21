"use client";

import { ACCOUNT_KINDS, accountPayout, hasCashflows, newAccount, newIncomeChange, newLoan, surplusAt } from "@/lib/cashflow";
import { inr } from "@/lib/format";
import type { AccountIn, HouseholdIn } from "@/lib/types";
import { Button, focusRing, HelpTip, MoneyField, NumField, SelectField, TextField } from "./ui";

type Err = (field: string) => string | undefined;

const KIND_OPTIONS = (Object.keys(ACCOUNT_KINDS) as AccountIn["kind"][]).map((k) => ({ value: k, label: ACCOUNT_KINDS[k].label }));

function Row({ title, onRemove, children }: { title: string; onRemove: () => void; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-slate-200 bg-slate-50/70 p-3.5">
      <div className="mb-2.5 flex items-center justify-between gap-2">
        <span className="text-sm font-semibold text-slate-800">{title}</span>
        <Button variant="danger" className="!px-2.5 !py-1 !text-xs" onClick={onRemove}>
          Remove
        </Button>
      </div>
      {children}
    </div>
  );
}

/** Optional money that is already spoken for: loans, EPF/PPF/NPS, a pay change and an emergency fund. */
export default function CashflowFields({
  household: hh,
  onChange,
  err,
}: {
  household: HouseholdIn;
  onChange: (patch: Partial<HouseholdIn>) => void;
  err: Err;
}) {
  const loans = hh.loans ?? [];
  const accounts = hh.accounts ?? [];
  const changes = hh.income_changes ?? [];
  const count = loans.length + accounts.length + changes.length + ((hh.emergency_months ?? 0) > 0 ? 1 : 0);
  const problem = err("household.loans") ?? err("household.accounts");
  const setLoan = (i: number, p: Partial<(typeof loans)[number]>) =>
    onChange({ loans: loans.map((x, j) => (j === i ? { ...x, ...p } : x)) });
  const setAcc = (i: number, p: Partial<AccountIn>) =>
    onChange({ accounts: accounts.map((x, j) => (j === i ? { ...x, ...p } : x)) });
  const setChg = (i: number, p: Partial<(typeof changes)[number]>) =>
    onChange({ income_changes: changes.map((x, j) => (j === i ? { ...x, ...p } : x)) });

  const previewYears = [0, 1, 2, 3, 5, 10];
  const showPreview = hasCashflows(hh) && Number.isFinite(hh.surplus) && Number.isFinite(hh.step_up);

  return (
    <details
      className="rounded-2xl border border-slate-200/90 bg-white p-5 shadow-[0_1px_2px_rgba(15,23,42,0.03),0_4px_14px_rgba(15,23,42,0.03)]"
      open={count > 0 || !!problem}
    >
      <summary className={`flex cursor-pointer items-center justify-between text-base font-semibold text-slate-900 ${focusRing}`}>
        <span>
          Loans, EPF/PPF/NPS, pay changes &amp; emergency fund{" "}
          <span className="ml-1 rounded-full bg-slate-100 px-2 py-0.5 text-xs font-medium text-slate-600">
            {count ? `${count} active` : "optional"}
          </span>
        </span>
      </summary>
      <p className="mt-2 text-sm text-slate-600">
        Money that is already spoken for. The plan subtracts these from what you can invest each year, adds account payouts when they arrive, and keeps an emergency fund in debt.
      </p>
      {problem && (
        <p role="alert" className="mt-2 rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm font-medium text-red-700">
          {problem}
        </p>
      )}

      {showPreview && (
        <div className="mt-4 rounded-xl border border-blue-100 bg-blue-50/50 p-3.5">
          <div className="text-xs font-semibold uppercase tracking-wider text-blue-900">
            Live net investable surplus preview
          </div>
          <div className="mt-2 grid grid-cols-3 gap-2 sm:grid-cols-6">
            {previewYears.map((t) => {
              const net = surplusAt(hh, t);
              return (
                <div key={t} className="rounded-lg bg-white px-2.5 py-2 shadow-2xs ring-1 ring-slate-200/70">
                  <div className="text-[11px] font-medium text-slate-500">{t === 0 ? "Year 0" : `Year ${t}`}</div>
                  <div className={`mt-0.5 text-xs font-bold tabular-nums ${net < 0 ? "text-red-700" : "text-slate-900"}`}>
                    {inr(net)}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      <section className="mt-5" aria-label="Loans">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">
            Loan instalments
            <HelpTip label="loan instalments">
              An EMI you pay out of the money you can invest, for the years that remain. The plan does not decide whether to prepay it.
            </HelpTip>
          </h3>
          {loans.length < 5 && (
            <Button variant="secondary" className="!px-3 !py-1.5 !text-xs" onClick={() => onChange({ loans: [...loans, newLoan()] })}>
              + Add a loan
            </Button>
          )}
        </div>
        <div className="mt-2.5 space-y-3">
          {loans.map((l, i) => (
            <Row key={i} title={l.name || `Loan ${i + 1}`} onRemove={() => onChange({ loans: loans.filter((_, j) => j !== i) })}>
              <div className="grid gap-3 sm:grid-cols-3">
                <TextField label="Name" value={l.name} onChange={(v) => setLoan(i, { name: v })} field={`household.loans.${i}.name`} error={err(`household.loans.${i}.name`)} />
                <MoneyField label="Monthly instalment" value={l.monthly_emi} onChange={(v) => setLoan(i, { monthly_emi: v })} field={`household.loans.${i}.monthly_emi`} error={err(`household.loans.${i}.monthly_emi`)} />
                <NumField label="Years left" value={l.years_left} onChange={(v) => setLoan(i, { years_left: Math.round(v) })} step="1" min={1} max={40} field={`household.loans.${i}.years_left`} error={err(`household.loans.${i}.years_left`)} />
              </div>
            </Row>
          ))}
        </div>
      </section>

      <section className="mt-5" aria-label="Retirement and savings accounts">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">
            EPF, PPF, NPS and similar accounts
            <HelpTip label="fixed-rate accounts">
              Contributions that grow at a fixed rate and arrive as cash at the payout year, where they join that year&apos;s money. Payouts are treated as tax-free, as EPF and PPF within limits are. Rates change, so check the one you enter.
            </HelpTip>
          </h3>
          {accounts.length < 5 && (
            <Button variant="secondary" className="!px-3 !py-1.5 !text-xs" onClick={() => onChange({ accounts: [...accounts, newAccount()] })}>
              + Add an account
            </Button>
          )}
        </div>
        <div className="mt-2.5 space-y-3">
          {accounts.map((a, i) => (
            <Row key={i} title={a.name || `Account ${i + 1}`} onRemove={() => onChange({ accounts: accounts.filter((_, j) => j !== i) })}>
              <div className="grid gap-3 sm:grid-cols-3">
                <SelectField
                  label="Type"
                  value={a.kind}
                  options={KIND_OPTIONS}
                  onChange={(v) => {
                    const k = v as AccountIn["kind"];
                    const d = ACCOUNT_KINDS[k];
                    setAcc(i, {
                      kind: k,
                      name:
                        a.name === ACCOUNT_KINDS[a.kind].label || a.name === a.kind
                          ? k === "OTHER"
                            ? "Other account"
                            : k
                          : a.name,
                      rate: d.rate,
                      payout_share: d.payout_share,
                      from_surplus: d.from_surplus,
                    });
                  }}
                />
                <TextField label="Name" value={a.name} onChange={(v) => setAcc(i, { name: v })} field={`household.accounts.${i}.name`} error={err(`household.accounts.${i}.name`)} />
                <MoneyField label="Put in each year" value={a.yearly_contribution} onChange={(v) => setAcc(i, { yearly_contribution: v })} field={`household.accounts.${i}.yearly_contribution`} error={err(`household.accounts.${i}.yearly_contribution`)} />
                <NumField label="Yearly return" value={a.rate} onChange={(v) => setAcc(i, { rate: v })} scale={100} suffix="%" step="0.1" min={0} max={0.2} field={`household.accounts.${i}.rate`} error={err(`household.accounts.${i}.rate`)} />
                <NumField label="Years until payout" value={a.years_to_payout} onChange={(v) => setAcc(i, { years_to_payout: Math.round(v) })} step="1" min={1} max={40} field={`household.accounts.${i}.years_to_payout`} error={err(`household.accounts.${i}.years_to_payout`)} />
                <NumField label="Share paid as cash" value={a.payout_share} onChange={(v) => setAcc(i, { payout_share: v })} scale={100} suffix="%" step="5" min={0.01} max={1} field={`household.accounts.${i}.payout_share`} error={err(`household.accounts.${i}.payout_share`)} />
                <NumField label="Yearly growth of contribution" value={a.growth} onChange={(v) => setAcc(i, { growth: v })} scale={100} suffix="%" step="0.5" min={-0.2} max={0.5} field={`household.accounts.${i}.growth`} error={err(`household.accounts.${i}.growth`)} />
                <label className="flex items-start gap-2 pt-6 text-sm text-slate-800 sm:col-span-2">
                  <input
                    type="checkbox"
                    checked={a.from_surplus}
                    className={`mt-0.5 size-4 rounded accent-blue-600 ${focusRing}`}
                    onChange={(e) => setAcc(i, { from_surplus: e.target.checked })}
                  />
                  <span>
                    Paid out of the money I can invest
                    <span className="block text-xs text-slate-500">
                      Untick if it is already deducted from your pay before that amount (typical for EPF).
                    </span>
                  </span>
                </label>
              </div>
              {Number.isFinite(a.yearly_contribution) && Number.isFinite(a.rate) && a.years_to_payout >= 1 && (
                <p className="mt-2.5 text-xs font-medium text-slate-600">
                  Projected payout: about <span className="text-slate-900">{inr(accountPayout(a))}</span> in year {a.years_to_payout}.{" "}
                  <span className="font-normal">{ACCOUNT_KINDS[a.kind].note}</span>
                </p>
              )}
            </Row>
          ))}
        </div>
      </section>

      <section className="mt-5" aria-label="Pay changes">
        <div className="flex items-center justify-between gap-2">
          <h3 className="text-sm font-semibold text-slate-900">
            Pay changes
            <HelpTip label="pay changes">
              Multiplies the money you can invest in those years: 50% for a career break, 130% after a promotion. Leave the end year blank for a permanent change.
            </HelpTip>
          </h3>
          {changes.length < 6 && (
            <Button variant="secondary" className="!px-3 !py-1.5 !text-xs" onClick={() => onChange({ income_changes: [...changes, newIncomeChange()] })}>
              + Add a change
            </Button>
          )}
        </div>
        <div className="mt-2.5 space-y-3">
          {changes.map((c, i) => (
            <Row key={i} title={`Change ${i + 1}`} onRemove={() => onChange({ income_changes: changes.filter((_, j) => j !== i) })}>
              <div className="grid gap-3 sm:grid-cols-3">
                <NumField label="From year" value={c.from_year} onChange={(v) => setChg(i, { from_year: Math.round(v) })} step="1" min={1} max={40} field={`household.income_changes.${i}.from_year`} error={err(`household.income_changes.${i}.from_year`)} hint="1 = next year" />
                <NumField label="Until year (blank = for good)" value={c.to_year ?? NaN} onChange={(v) => setChg(i, { to_year: Number.isFinite(v) ? Math.round(v) : null })} step="1" min={2} max={41} field={`household.income_changes.${i}.to_year`} error={err(`household.income_changes.${i}.to_year`)} hint="Not included" />
                <NumField label="Money you can invest then" value={c.factor} onChange={(v) => setChg(i, { factor: v })} scale={100} suffix="% of usual" step="5" min={0} max={3} field={`household.income_changes.${i}.factor`} error={err(`household.income_changes.${i}.factor`)} />
              </div>
            </Row>
          ))}
        </div>
      </section>

      <section className="mt-5" aria-label="Emergency fund">
        <h3 className="text-sm font-semibold text-slate-900">
          Emergency fund
          <HelpTip label="emergency fund">
            Months of expenses kept in debt (safe, easy to sell) at every point of the plan, rising with prices. If goals fall due while markets are weak the plan may let it dip, and the results say so.
          </HelpTip>
        </h3>
        <div className="mt-2.5 grid gap-3 sm:grid-cols-3">
          <NumField
            label="Months of expenses"
            value={hh.emergency_months ?? 0}
            onChange={(v) => onChange({ emergency_months: Number.isFinite(v) ? v : 0 })}
            step="1"
            min={0}
            max={24}
            field="household.emergency_months"
            error={err("household.emergency_months")}
            hint="0 = no emergency fund"
          />
          <MoneyField
            label="Monthly expenses"
            value={hh.monthly_expenses ?? 0}
            onChange={(v) => onChange({ monthly_expenses: Number.isFinite(v) ? v : 0 })}
            field="household.monthly_expenses"
            error={err("household.monthly_expenses")}
          />
          {(hh.emergency_months ?? 0) > 0 && (hh.monthly_expenses ?? 0) > 0 && (
            <div className="flex items-center rounded-xl bg-slate-50 px-3.5 py-2 text-sm text-slate-700">
              Kept in debt: <strong className="ml-1 text-slate-900">{inr((hh.emergency_months ?? 0) * (hh.monthly_expenses ?? 0))}</strong>
            </div>
          )}
        </div>
      </section>
    </details>
  );
}
