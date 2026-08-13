#!/usr/bin/env python3
"""
Tax Calculator — US federal + California income tax estimator.

Mirrors the logic of the HTML/JS version: federal + CA brackets for
2025 and 2026, standard/itemized deduction, FICA (Social Security +
Medicare, incl. Additional Medicare Tax), and a full bracket-by-bracket
breakdown.

For planning purposes only — not tax advice. Doesn't account for
capital gains, credits (Child Tax Credit, EITC, etc.), NIIT, or CA SDI.
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field

# ---------------------------------------------------------------------------
# Data: federal + California brackets, standard deductions, FICA wage base.
# Federal figures: IRS Revenue Procedure 2025-32 (2026) / 2024-40 (2025).
# California figures: FTB 2025 schedule, reused as an approximation for 2026
# (2026 CA brackets were not yet finalized at the time this was written;
# CA typically applies a small, low-single-digit inflation adjustment).
# ---------------------------------------------------------------------------

FilingStatus = str  # "single" | "mfj" | "hoh"

FEDERAL_STANDARD_DEDUCTION = {
    2026: {"single": 16100, "mfj": 32200, "hoh": 24150},
    2025: {"single": 15750, "mfj": 31500, "hoh": 23625},
}

FEDERAL_BRACKETS = {
    2026: {
        "single": [(0, .10), (12400, .12), (50400, .22), (105700, .24),
                   (201775, .32), (256225, .35), (640600, .37)],
        "mfj":    [(0, .10), (24800, .12), (100800, .22), (211400, .24),
                   (403550, .32), (512450, .35), (768700, .37)],
        "hoh":    [(0, .10), (17700, .12), (67450, .22), (105700, .24),
                   (201775, .32), (256200, .35), (640600, .37)],
    },
    2025: {
        "single": [(0, .10), (11925, .12), (48475, .22), (103350, .24),
                   (197300, .32), (250525, .35), (626350, .37)],
        "mfj":    [(0, .10), (23850, .12), (96950, .22), (206700, .24),
                   (394600, .32), (501050, .35), (751600, .37)],
        "hoh":    [(0, .10), (17000, .12), (64850, .22), (103350, .24),
                   (197300, .32), (250500, .35), (626350, .37)],
    },
}

SS_WAGE_BASE = {2026: 184500, 2025: 176100}

# California brackets (2025 FTB schedule; reused for 2026 as an approximation)
CA_BRACKETS = {
    "single": [(0, .01), (11079, .02), (26264, .04), (41452, .06),
               (57542, .08), (72724, .093), (371479, .103),
               (445771, .113), (677274, .123)],
    "mfj":    [(0, .01), (22158, .02), (52528, .04), (82904, .06),
               (115084, .08), (145448, .093), (742958, .103),
               (891542, .113), (1354548, .123)],
    "hoh":    [(0, .01), (22173, .02), (52530, .04), (67716, .06),
               (83805, .08), (98990, .093), (505208, .103),
               (606251, .113), (1000000, .123)],
}
CA_STANDARD_DEDUCTION = {"single": 5540, "mfj": 11080, "hoh": 5540}
CA_MILLIONAIRE_SURTAX_THRESHOLD = 1_000_000
CA_MILLIONAIRE_SURTAX_RATE = 0.01

FICA_SS_RATE = 0.062
FICA_MEDICARE_RATE = 0.0145
ADDL_MEDICARE_RATE = 0.009
ADDL_MEDICARE_THRESHOLD = {"single": 200_000, "mfj": 250_000, "hoh": 200_000}


@dataclass
class BracketRow:
    rate: float
    lo: float
    hi: float
    taxed_amount: float
    tax: float

    @property
    def applies(self) -> bool:
        return self.taxed_amount > 0


@dataclass
class BracketResult:
    tax: float
    rows: list[BracketRow] = field(default_factory=list)
    marginal_rate: float = 0.0


def bracket_tax(income: float, brackets: list[tuple[float, float]]) -> BracketResult:
    """Apply a progressive bracket schedule to `income`."""
    total_tax = 0.0
    rows: list[BracketRow] = []
    marginal_rate = brackets[0][1]

    for i, (lo, rate) in enumerate(brackets):
        hi = brackets[i + 1][0] if i + 1 < len(brackets) else float("inf")
        taxed_amount = max(0.0, min(income, hi) - lo) if income > lo else 0.0
        tax = taxed_amount * rate
        total_tax += tax
        rows.append(BracketRow(rate, lo, hi, taxed_amount, tax))
        if income > lo:
            marginal_rate = rate

    return BracketResult(tax=total_tax, rows=rows, marginal_rate=marginal_rate)


@dataclass
class TaxInputs:
    gross_income: float
    filing_status: FilingStatus = "single"
    pre_tax_deductions: float = 0.0
    deduction_mode: str = "standard"       # "standard" | "itemized"
    itemized_amount: float = 0.0
    tax_year: int = 2026
    include_ca: bool = True
    include_fica: bool = True


@dataclass
class TaxResult:
    agi: float
    federal_taxable: float
    federal: BracketResult
    ca_taxable: float
    ca: BracketResult
    ca_surtax: float
    social_security: float
    medicare: float
    additional_medicare: float
    total_tax: float
    take_home: float
    effective_rate: float
    marginal_rate: float


def calculate(inputs: TaxInputs) -> TaxResult:
    year_std = FEDERAL_STANDARD_DEDUCTION[inputs.tax_year]
    year_fed_brackets = FEDERAL_BRACKETS[inputs.tax_year]
    ss_wage_base = SS_WAGE_BASE[inputs.tax_year]

    agi = max(0.0, inputs.gross_income - inputs.pre_tax_deductions)

    # --- Federal ---
    fed_deduction = (
        year_std[inputs.filing_status]
        if inputs.deduction_mode == "standard"
        else inputs.itemized_amount
    )
    federal_taxable = max(0.0, agi - fed_deduction)
    federal = bracket_tax(federal_taxable, year_fed_brackets[inputs.filing_status])

    # --- California ---
    ca_taxable = 0.0
    ca = BracketResult(tax=0.0, rows=[], marginal_rate=0.0)
    ca_surtax = 0.0
    if inputs.include_ca:
        ca_deduction = (
            CA_STANDARD_DEDUCTION[inputs.filing_status]
            if inputs.deduction_mode == "standard"
            else inputs.itemized_amount
        )
        ca_taxable = max(0.0, agi - ca_deduction)
        ca = bracket_tax(ca_taxable, CA_BRACKETS[inputs.filing_status])
        if ca_taxable > CA_MILLIONAIRE_SURTAX_THRESHOLD:
            ca_surtax = (ca_taxable - CA_MILLIONAIRE_SURTAX_THRESHOLD) * CA_MILLIONAIRE_SURTAX_RATE

    # --- FICA (on gross wages) ---
    ss = medicare = addl_medicare = 0.0
    if inputs.include_fica:
        ss = min(inputs.gross_income, ss_wage_base) * FICA_SS_RATE
        medicare = inputs.gross_income * FICA_MEDICARE_RATE
        addl_threshold = ADDL_MEDICARE_THRESHOLD[inputs.filing_status]
        if inputs.gross_income > addl_threshold:
            addl_medicare = (inputs.gross_income - addl_threshold) * ADDL_MEDICARE_RATE

    total_tax = federal.tax + ca.tax + ca_surtax + ss + medicare + addl_medicare
    take_home = inputs.gross_income - total_tax
    effective_rate = (total_tax / inputs.gross_income * 100) if inputs.gross_income > 0 else 0.0
    marginal_rate = max(federal.marginal_rate, ca.marginal_rate) * 100

    return TaxResult(
        agi=agi,
        federal_taxable=federal_taxable,
        federal=federal,
        ca_taxable=ca_taxable,
        ca=ca,
        ca_surtax=ca_surtax,
        social_security=ss,
        medicare=medicare,
        additional_medicare=addl_medicare,
        total_tax=total_tax,
        take_home=take_home,
        effective_rate=effective_rate,
        marginal_rate=marginal_rate,
    )


# ---------------------------------------------------------------------------
# Presentation
# ---------------------------------------------------------------------------

def money(n: float) -> str:
    return f"${n:,.0f}"


def fmt_range(lo: float, hi: float) -> str:
    if hi == float("inf"):
        return f"{money(lo)}+"
    return f"{money(lo)} – {money(hi)}"


def print_bracket_table(title: str, result: BracketResult) -> None:
    print(f"\n{title}")
    print(f"{'Rate':>6}  {'Bracket':<24} {'Tax in bracket':>15}")
    for row in result.rows:
        marker = " <-- marginal" if row.rate == result.marginal_rate and row.applies else ""
        rate_str = f"{row.rate * 100:.1f}%"
        print(f"{rate_str:>6}  {fmt_range(row.lo, row.hi):<24} {money(row.tax):>15}{marker}")


def print_report(inputs: TaxInputs, result: TaxResult) -> None:
    print("=" * 55)
    print(f" TAX ESTIMATE — {inputs.tax_year}  ({inputs.filing_status.upper()})")
    print("=" * 55)
    print(f"{'Gross income:':<28}{money(inputs.gross_income):>15}")
    print(f"{'Pre-tax deductions:':<28}{money(inputs.pre_tax_deductions):>15}")
    print(f"{'AGI:':<28}{money(result.agi):>15}")
    print(f"{'Federal taxable income:':<28}{money(result.federal_taxable):>15}")
    print("-" * 55)
    print(f"{'Federal tax:':<28}{money(result.federal.tax):>15}")
    if inputs.include_ca:
        print(f"{'California tax:':<28}{money(result.ca.tax + result.ca_surtax):>15}")
    if inputs.include_fica:
        print(f"{'Social Security:':<28}{money(result.social_security):>15}")
        print(f"{'Medicare (incl. addl.):':<28}{money(result.medicare + result.additional_medicare):>15}")
    print("-" * 55)
    print(f"{'TOTAL TAX:':<28}{money(result.total_tax):>15}")
    print(f"{'TAKE-HOME (annual):':<28}{money(result.take_home):>15}")
    print(f"{'Take-home (monthly):':<28}{money(result.take_home / 12):>15}")
    print(f"{'Effective rate:':<28}{result.effective_rate:>14.1f}%")
    print(f"{'Marginal rate:':<28}{result.marginal_rate:>14.0f}%")

    print_bracket_table("Federal bracket breakdown:", result.federal)
    if inputs.include_ca:
        print_bracket_table("California bracket breakdown:", result.ca)
        if result.ca_surtax > 0:
            print(f"{'+1.0%':>6}  {'Mental health surtax, $1M+':<24} {money(result.ca_surtax):>15}")

    print("\nEstimates only — not tax advice. Excludes capital gains, credits,")
    print("NIIT, and CA SDI.")


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="US federal + California income tax estimator.")
    parser.add_argument("--income", type=float, required=True, help="Gross annual income")
    parser.add_argument("--status", choices=["single", "mfj", "hoh"], default="single",
                         help="Filing status (default: single)")
    parser.add_argument("--pretax", type=float, default=0.0,
                         help="Pre-tax deductions, e.g. 401(k)/HSA contributions")
    parser.add_argument("--year", type=int, choices=[2025, 2026], default=2026,
                         help="Tax year (default: 2026)")
    parser.add_argument("--itemize", type=float, default=None,
                         help="Itemized deduction total (omit to use the standard deduction)")
    parser.add_argument("--no-ca", action="store_true", help="Exclude California state tax")
    parser.add_argument("--no-fica", action="store_true", help="Exclude Social Security/Medicare")
    return parser


def main() -> None:
    args = build_parser().parse_args()

    inputs = TaxInputs(
        gross_income=args.income,
        filing_status=args.status,
        pre_tax_deductions=args.pretax,
        deduction_mode="itemized" if args.itemize is not None else "standard",
        itemized_amount=args.itemize or 0.0,
        tax_year=args.year,
        include_ca=not args.no_ca,
        include_fica=not args.no_fica,
    )
    result = calculate(inputs)
    print_report(inputs, result)


if __name__ == "__main__":
    main()
