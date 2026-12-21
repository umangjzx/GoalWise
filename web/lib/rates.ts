// GENERATED from data/rates.yaml by scripts/sync_rates.py. Do not edit by hand.

export interface RateEntry {
  value: number;
  label: string;
  kind: "policy" | "assumption";
  status: "official" | "secondary" | "assumption";
  as_of: string;
  valid_to?: string;
  period: string;
  source: string;
  url?: string;
}

export const RATES = {
  "ppf_rate": {
    "value": 0.071,
    "label": "PPF interest rate",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-09-30",
    "valid_to": "2026-12-31",
    "period": "Oct-Dec 2026 (reviewed every quarter)",
    "source": "Ministry of Finance notification of 30 Sep 2026, as reported by Business Today",
    "url": "https://www.businesstoday.in/personal-finance/story/small-savings-scheme-interest-rates-unchanged-for-q3-fy27-check-ppf-scss-ssy-rates-558892-2026-09-30"
  },
  "epf_rate": {
    "value": 0.0825,
    "label": "EPF interest rate",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-06-30",
    "valid_to": "2027-03-31",
    "period": "FY 2025-26 (the rate for FY 2026-27 is declared in early 2027)",
    "source": "EPFO trustees set 8.25% in March 2026; central government approval reported in June 2026",
    "url": "https://www.businesstoday.in/personal-finance/story/epfo-approves-825-interest-rate-for-2025-26-518810-2026-03-02"
  },
  "nps_return": {
    "value": 0.09,
    "label": "NPS long-run return used as a starting point",
    "kind": "assumption",
    "status": "assumption",
    "as_of": "2026-12-09",
    "period": "NPS has no fixed rate; the figure is an editable starting point",
    "source": "the author's planning assumption"
  },
  "equity_ltcg_rate": {
    "value": 0.125,
    "label": "Equity long-term capital gains tax (held over 12 months)",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-12-09",
    "valid_to": "2027-03-31",
    "period": "FY 2026-27 (Budget 2026 left it unchanged; carried into the Income-tax Act 2025)",
    "source": "Business Standard report on Budget 2026",
    "url": "https://www.business-standard.com/budget/news/budget-2026-ltcg-tax-rates-unchanged-for-fy27-fm-sitharaman-126020100424_1.html"
  },
  "equity_ltcg_exempt": {
    "value": 125000,
    "label": "Equity long-term gains exempt each year (rupees)",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-12-09",
    "valid_to": "2027-03-31",
    "period": "FY 2026-27",
    "source": "Business Standard report on Budget 2026",
    "url": "https://www.business-standard.com/budget/news/budget-2026-ltcg-tax-rates-unchanged-for-fy27-fm-sitharaman-126020100424_1.html"
  },
  "new_regime_standard_deduction": {
    "value": 75000,
    "label": "Standard deduction for salaried people, new tax regime (rupees)",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-12-09",
    "valid_to": "2027-03-31",
    "period": "FY 2026-27 (unchanged by Budget 2026)",
    "source": "Business Today, tax slabs FY 2026-27",
    "url": "https://www.businesstoday.in/personal-finance/tax/story/tax-slabs-fy-2026-27-what-budget-2026-changed-for-individual-taxpayers-and-which-regime-works-best-514044-2026-02-01"
  },
  "new_regime_rebate": {
    "value": 60000,
    "label": "Section 87A rebate, new regime, income up to 12 lakh (rupees)",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-12-09",
    "valid_to": "2027-03-31",
    "period": "FY 2026-27 (unchanged by Budget 2026)",
    "source": "Business Today, tax slabs FY 2026-27",
    "url": "https://www.businesstoday.in/personal-finance/tax/story/tax-slabs-fy-2026-27-what-budget-2026-changed-for-individual-taxpayers-and-which-regime-works-best-514044-2026-02-01"
  },
  "old_regime_standard_deduction": {
    "value": 50000,
    "label": "Standard deduction for salaried people, old tax regime (rupees)",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-12-09",
    "valid_to": "2027-03-31",
    "period": "FY 2026-27",
    "source": "Tata Capital tax-slab page (one source only; confirm with a tax adviser)",
    "url": "https://www.tatacapital.com/blog/wealth-services/personal-income-tax-slabs/"
  },
  "education_loan_interest_years": {
    "value": 8,
    "label": "Years education-loan interest can be deducted",
    "kind": "policy",
    "status": "secondary",
    "as_of": "2026-12-09",
    "valid_to": "2027-03-31",
    "period": "Section 129 of the Income-tax Act 2025 (this was Section 80E before 1 April 2026); old regime only",
    "source": "ICICI Prudential Life and Bajaj Finserv explainers; the Income Tax Department section pages returned 403 when fetched",
    "url": "https://www.incometaxindia.gov.in/w/section-129-90"
  },
  "repo_rate": {
    "value": 0.06,
    "label": "RBI policy repo rate",
    "kind": "policy",
    "status": "official",
    "as_of": "2026-12-04",
    "valid_to": "2027-02-05",
    "period": "after the December 2026 MPC meeting (next meeting 3-5 Feb 2027)",
    "source": "RBI Monetary Policy Statement, 4 Dec 2026 (raised by 50 bps)",
    "url": "https://www.rbi.org.in/scripts/FS_PressRelease.aspx?prid=64116"
  }
} as const satisfies Record<string, RateEntry>;

export type RateKey = keyof typeof RATES;
/** A rate as a percent string, e.g. 0.071 -> "7.1%". */
export const ratePct = (k: RateKey): string => `${parseFloat((RATES[k].value * 100).toFixed(2))}%`;
