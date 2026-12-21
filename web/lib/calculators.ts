import { RATES } from "./rates";
/** Pure client-side Indian financial calculators for the Goalwise Toolkit. */

export interface SipYearRow {
  year: number;
  invested: number;
  nominalGross: number;
  nominalNet: number;
  realNet: number;
  feeDrag: number;
}

export interface SipSimulation {
  rows: SipYearRow[];
  totalInvested: number;
  nominalFinal: number;
  realFinal: number;
  afterTaxNominal: number;
  afterTaxReal: number;
  taxPaid: number;
  feeDrag: number;
}

export function simulateSip(params: {
  lump: number;
  monthly: number;
  stepUp: number;
  years: number;
  annualReturn: number;
  annualFee: number;
  inflation: number;
  ltcgTax: boolean;
}): SipSimulation {
  const { lump, monthly, stepUp, years, annualReturn, annualFee, inflation, ltcgTax } = params;
  const rGrossM = Math.pow(1 + Math.max(-0.99, annualReturn), 1 / 12) - 1;
  const rNetM = Math.pow(1 + Math.max(-0.99, annualReturn - annualFee), 1 / 12) - 1;

  let balGross = Math.max(0, lump);
  let balNet = Math.max(0, lump);
  let invested = Math.max(0, lump);
  let curMonthly = Math.max(0, monthly);

  const rows: SipYearRow[] = [
    { year: 0, invested, nominalGross: balGross, nominalNet: balNet, realNet: balNet, feeDrag: 0 },
  ];

  for (let y = 1; y <= years; y++) {
    for (let m = 0; m < 12; m++) {
      balGross = (balGross + curMonthly) * (1 + rGrossM);
      balNet = (balNet + curMonthly) * (1 + rNetM);
      invested += curMonthly;
    }
    const deflator = Math.pow(1 + Math.max(0, inflation), y);
    rows.push({
      year: y,
      invested,
      nominalGross: balGross,
      nominalNet: balNet,
      realNet: balNet / deflator,
      feeDrag: Math.max(0, balGross - balNet),
    });
    curMonthly *= 1 + stepUp;
  }

  const gain = Math.max(0, balNet - invested);
  const taxPaid = ltcgTax ? Math.max(0, gain - RATES.equity_ltcg_exempt.value) * RATES.equity_ltcg_rate.value : 0;
  const afterTaxNominal = balNet - taxPaid;
  const deflatorEnd = Math.pow(1 + Math.max(0, inflation), years);

  return {
    rows,
    totalInvested: invested,
    nominalFinal: balNet,
    realFinal: balNet / deflatorEnd,
    afterTaxNominal,
    afterTaxReal: afterTaxNominal / deflatorEnd,
    taxPaid,
    feeDrag: Math.max(0, balGross - balNet),
  };
}

/** Exact starting monthly SIP needed to reach `targetNominal` given lump sum, step-up, net return, and years. */
export function solveMonthlySipForTarget(params: {
  targetNominal: number;
  lump: number;
  stepUp: number;
  years: number;
  netAnnualReturn: number;
}): number {
  const { targetNominal, lump, stepUp, years, netAnnualReturn } = params;
  const rM = Math.pow(1 + Math.max(-0.99, netAnnualReturn), 1 / 12) - 1;
  const lumpFv = lump * Math.pow(1 + rM, years * 12);
  const gap = targetNominal - lumpFv;
  if (gap <= 0) return 0;

  // Value of ₹1/month starting today with annual step-up
  let unitFv = 0;
  let mAmt = 1;
  for (let y = 0; y < years; y++) {
    for (let m = 0; m < 12; m++) {
      unitFv = (unitFv + mAmt) * (1 + rM);
    }
    mAmt *= 1 + stepUp;
  }
  return unitFv > 0 ? gap / unitFv : 0;
}

// ------------------------------------------------------------------------------------------------ Tax Regime Comparator
export interface TaxInput {
  grossSalary: number;
  otherIncome: number;
  salaried: boolean;
  sec80c: number;
  sec80d: number;
  nps80ccd1b: number;
  hra: number;
  homeLoan24b: number;
  eduLoan80e: number;
}

export interface TaxBreakdown {
  taxableIncome: number;
  deductionsUsed: number;
  slabTax: number;
  rebate87A: number;
  surcharge: number;
  cess: number;
  totalTax: number;
  effectiveRate: number;
  monthlyInHand: number;
  slabs: { label: string; tax: number }[];
}

function slabCalc(income: number, brackets: [number, number, string][]): { tax: number; slabs: { label: string; tax: number }[] } {
  let prev = 0;
  let total = 0;
  const slabs: { label: string; tax: number }[] = [];
  for (const [limit, rate, label] of brackets) {
    if (income > prev) {
      const amt = Math.min(income, limit) - prev;
      const t = Math.max(0, amt) * rate;
      total += t;
      slabs.push({ label, tax: t });
    } else {
      slabs.push({ label, tax: 0 });
    }
    prev = limit;
  }
  return { tax: total, slabs };
}

function surchargeRate(taxable: number, isNew: boolean): number {
  if (taxable <= 5_000_000) return 0;
  if (taxable <= 10_000_000) return 0.1;
  if (taxable <= 20_000_000) return 0.15;
  if (taxable <= 50_000_000) return 0.25;
  return isNew ? 0.25 : 0.37;
}

export function compareTaxRegimes(inp: TaxInput): {
  grossTotal: number;
  newRegime: TaxBreakdown;
  oldRegime: TaxBreakdown;
  winner: "new" | "old" | "tie";
  savings: number;
  breakEvenDeduction: number;
} {
  const grossTotal = Math.max(0, inp.grossSalary) + Math.max(0, inp.otherIncome);

  // New Regime (FY 2025-26 / 2026-27 Budget rules: Std Ded 75k, slabs up to 24L+, 87A up to 12L)
  const newStdDed = inp.salaried ? Math.min(inp.grossSalary, RATES.new_regime_standard_deduction.value) : 0;
  const newTaxable = Math.max(0, grossTotal - newStdDed);
  const newSlabs = slabCalc(newTaxable, [
    [400_000, 0, "0 – ₹4L (0%)"],
    [800_000, 0.05, "₹4L – ₹8L (5%)"],
    [1_200_000, 0.1, "₹8L – ₹12L (10%)"],
    [1_600_000, 0.15, "₹12L – ₹16L (15%)"],
    [2_000_000, 0.2, "₹16L – ₹20L (20%)"],
    [2_400_000, 0.25, "₹20L – ₹24L (25%)"],
    [Infinity, 0.3, "Above ₹24L (30%)"],
  ]);
  let newRebate = 0;
  let newTaxAfterRebate = newSlabs.tax;
  if (newTaxable <= 1_200_000) {
    newRebate = Math.min(RATES.new_regime_rebate.value, newSlabs.tax);
    newTaxAfterRebate = Math.max(0, newSlabs.tax - newRebate);
  } else if (newTaxable > 1_200_000 && newSlabs.tax > newTaxable - 1_200_000) {
    // Marginal relief right above ₹12L
    newTaxAfterRebate = newTaxable - 1_200_000;
    newRebate = Math.max(0, newSlabs.tax - newTaxAfterRebate);
  }
  const newSurcharge = newTaxAfterRebate * surchargeRate(newTaxable, true);
  const newCess = (newTaxAfterRebate + newSurcharge) * 0.04;
  const newTotal = newTaxAfterRebate + newSurcharge + newCess;

  // Old Regime (Std Ded 50k, 80C cap 1.5L, NPS 50k, 24b cap 2L, 80D, HRA, education-loan interest, Section 129 / formerly 80E, uncapped)
  const oldStdDed = inp.salaried ? Math.min(inp.grossSalary, RATES.old_regime_standard_deduction.value) : 0;
  const oldOtherDed =
    Math.min(150_000, Math.max(0, inp.sec80c)) +
    Math.max(0, inp.sec80d) +
    Math.min(50_000, Math.max(0, inp.nps80ccd1b)) +
    Math.max(0, inp.hra) +
    Math.min(200_000, Math.max(0, inp.homeLoan24b)) +
    Math.max(0, inp.eduLoan80e);
  const oldDedTotal = oldStdDed + oldOtherDed;
  const oldTaxable = Math.max(0, grossTotal - oldDedTotal);
  const oldSlabs = slabCalc(oldTaxable, [
    [250_000, 0, "0 – ₹2.5L (0%)"],
    [500_000, 0.05, "₹2.5L – ₹5L (5%)"],
    [1_000_000, 0.2, "₹5L – ₹10L (20%)"],
    [Infinity, 0.3, "Above ₹10L (30%)"],
  ]);
  const oldRebate = oldTaxable <= 500_000 ? Math.min(12_500, oldSlabs.tax) : 0;
  const oldTaxAfterRebate = Math.max(0, oldSlabs.tax - oldRebate);
  const oldSurcharge = oldTaxAfterRebate * surchargeRate(oldTaxable, false);
  const oldCess = (oldTaxAfterRebate + oldSurcharge) * 0.04;
  const oldTotal = oldTaxAfterRebate + oldSurcharge + oldCess;

  const diff = oldTotal - newTotal;
  const winner: "new" | "old" | "tie" = Math.abs(diff) < 100 ? "tie" : diff > 0 ? "new" : "old";

  // Binary search: what total old-regime deduction (excl std ded) would make oldTotal <= newTotal?
  let lo = 0;
  let hi = grossTotal;
  for (let i = 0; i < 32; i++) {
    const mid = (lo + hi) / 2;
    const t = Math.max(0, grossTotal - oldStdDed - mid);
    const s = slabCalc(t, [
      [250_000, 0, ""],
      [500_000, 0.05, ""],
      [1_000_000, 0.2, ""],
      [Infinity, 0.3, ""],
    ]).tax;
    const reb = t <= 500_000 ? Math.min(12_500, s) : 0;
    const tot = (s - reb) * (1 + surchargeRate(t, false)) * 1.04;
    if (tot > newTotal) lo = mid;
    else hi = mid;
  }

  return {
    grossTotal,
    newRegime: {
      taxableIncome: newTaxable,
      deductionsUsed: newStdDed,
      slabTax: newSlabs.tax,
      rebate87A: newRebate,
      surcharge: newSurcharge,
      cess: newCess,
      totalTax: newTotal,
      effectiveRate: grossTotal > 0 ? newTotal / grossTotal : 0,
      monthlyInHand: Math.max(0, (grossTotal - newTotal) / 12),
      slabs: newSlabs.slabs,
    },
    oldRegime: {
      taxableIncome: oldTaxable,
      deductionsUsed: oldDedTotal,
      slabTax: oldSlabs.tax,
      rebate87A: oldRebate,
      surcharge: oldSurcharge,
      cess: oldCess,
      totalTax: oldTotal,
      effectiveRate: grossTotal > 0 ? oldTotal / grossTotal : 0,
      monthlyInHand: Math.max(0, (grossTotal - oldTotal) / 12),
      slabs: oldSlabs.slabs,
    },
    winner,
    savings: Math.abs(diff),
    breakEvenDeduction: Math.ceil(hi),
  };
}

// ------------------------------------------------------------------------------------------------ Loan Prepayment vs Invest
export interface PrepayResult {
  baseEmi: number;
  baseMonths: number;
  baseTotalInterest: number;
  prepayMonths: number;
  prepayTotalInterest: number;
  monthsSaved: number;
  interestSaved: number;
  investCorpusAtPrepayEnd: number;
  totalExtraPutIn: number;
  schedule: { year: number; baseBalance: number; prepayBalance: number; investCorpus: number }[];
}

export function simulateLoanPrepay(params: {
  principal: number;
  annualRate: number;
  years: number;
  extraMonthly: number;
  extraYearly: number;
  investReturnPostTax: number;
}): PrepayResult {
  const { principal, annualRate, years, extraMonthly, extraYearly, investReturnPostTax } = params;
  const n = Math.max(1, Math.round(years * 12));
  const rM = Math.max(0, annualRate) / 12;
  const baseEmi = rM > 0 ? (principal * rM * Math.pow(1 + rM, n)) / (Math.pow(1 + rM, n) - 1) : principal / n;

  let bBase = principal;
  let bPre = principal;
  let intBase = 0;
  let intPre = 0;
  let mBase = 0;
  let mPre = 0;
  let inv = 0;
  let totalExtra = 0;
  const invM = Math.pow(1 + Math.max(-0.5, investReturnPostTax), 1 / 12) - 1;

  const schedule: { year: number; baseBalance: number; prepayBalance: number; investCorpus: number }[] = [
    { year: 0, baseBalance: principal, prepayBalance: principal, investCorpus: 0 },
  ];

  for (let m = 1; m <= n; m++) {
    if (bBase > 0.01) {
      const ib = bBase * rM;
      const pb = Math.min(bBase, baseEmi - ib);
      bBase = Math.max(0, bBase - pb);
      intBase += ib;
      mBase = m;
    }

    const extraThisMonth = extraMonthly + (m % 12 === 0 ? extraYearly : 0);
    if (bPre > 0.01) {
      const ip = bPre * rM;
      const pp = Math.min(bPre, Math.max(0, baseEmi + extraThisMonth - ip));
      bPre = Math.max(0, bPre - pp);
      intPre += ip;
      mPre = m;
      totalExtra += extraThisMonth;
      inv = (inv + extraThisMonth) * (1 + invM);
    } else {
      inv = inv * (1 + invM);
    }

    if (m % 12 === 0 || m === n) {
      schedule.push({
        year: Math.ceil(m / 12),
        baseBalance: bBase,
        prepayBalance: bPre,
        investCorpus: inv,
      });
    }
  }

  return {
    baseEmi,
    baseMonths: mBase,
    baseTotalInterest: intBase,
    prepayMonths: mPre,
    prepayTotalInterest: intPre,
    monthsSaved: Math.max(0, mBase - mPre),
    interestSaved: Math.max(0, intBase - intPre),
    investCorpusAtPrepayEnd: inv,
    totalExtraPutIn: totalExtra,
    schedule,
  };
}

// ------------------------------------------------------------------------------------------------ FIRE & Retirement
export interface FireResult {
  fireNumberToday: number;
  coastFireToday: number;
  fireAge: number | null;
  yearsToFire: number | null;
  trajectory: { age: number; corpusReal: number; fireTargetReal: number }[];
}

export function simulateFire(params: {
  age: number;
  monthlyExpenses: number;
  currentCorpus: number;
  monthlySavings: number;
  stepUp: number;
  preRetireReturn: number;
  postRetireReturn: number;
  inflation: number;
  swr: number;
  multiplier: number;
}): FireResult {
  const { age, monthlyExpenses, currentCorpus, monthlySavings, stepUp, preRetireReturn, postRetireReturn, inflation, swr, multiplier } = params;
  const annualExpenseToday = Math.max(1, monthlyExpenses * 12 * multiplier);
  const fireNumberToday = annualExpenseToday / Math.max(0.01, swr);

  const realPre = (1 + preRetireReturn) / (1 + inflation) - 1;
  const realPost = (1 + postRetireReturn) / (1 + inflation) - 1;
  const yearsTo60 = Math.max(1, 60 - age);
  const coastFireToday = fireNumberToday / Math.pow(1 + Math.max(0.001, realPre), yearsTo60);

  let corpus = Math.max(0, currentCorpus);
  let annualSave = Math.max(0, monthlySavings * 12);
  let fireAge: number | null = corpus >= fireNumberToday ? age : null;
  let retired = corpus >= fireNumberToday;

  const trajectory: { age: number; corpusReal: number; fireTargetReal: number }[] = [
    { age, corpusReal: corpus, fireTargetReal: fireNumberToday },
  ];

  for (let a = age + 1; a <= 90; a++) {
    if (!retired) {
      corpus = corpus * (1 + realPre) + annualSave;
      annualSave *= 1 + stepUp;
      if (corpus >= fireNumberToday) {
        retired = true;
        fireAge = a;
      }
    } else {
      corpus = Math.max(0, (corpus - annualExpenseToday) * (1 + realPost));
    }
    trajectory.push({ age: a, corpusReal: corpus, fireTargetReal: fireNumberToday });
  }

  return {
    fireNumberToday,
    coastFireToday,
    fireAge,
    yearsToFire: fireAge !== null ? fireAge - age : null,
    trajectory,
  };
}
