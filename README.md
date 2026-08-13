# Tax Calculator

A single-file, client-side US federal + California income tax estimator.

## Features
- Federal income tax (2025 & 2026 brackets)
- California state income tax (progressive brackets + $1M mental health surtax)
- FICA (Social Security + Medicare, incl. Additional Medicare Tax)
- Standard vs. itemized deduction toggle
- Pre-tax deduction input (401k, HSA, etc.)
- Live bracket-by-bracket breakdown
- No build step, no dependencies — just open `index.html` in a browser

## Disclaimer
For planning purposes only. Not tax advice. Does not account for capital
gains, tax credits (Child Tax Credit, EITC, etc.), NIIT, or CA SDI.

## Python CLI version

`tax_calculator.py` — same logic, no dependencies (standard library only).

```bash
python3 tax_calculator.py --income 150000 --status single --pretax 12000
```

Options: `--status {single,mfj,hoh}`, `--pretax`, `--itemize`, `--year {2025,2026}`,
`--no-ca`, `--no-fica`.
