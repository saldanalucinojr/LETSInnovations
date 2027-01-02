"""What the government takes from a salary in the Philippines. Pure arithmetic, no database.

A payslip stores its own amounts, so a change here never touches a payroll already made.
Look here every January, and whenever an agency announces a new rate:
- SSS: Circular 2024-006, in force since January 2025. 15% of the monthly salary credit: 10% employer, 5% employee.
- PhilHealth: 5% of the monthly basic salary, half each, on 10,000 to 100,000.
- Pag-IBIG: 2% each on up to 10,000 since February 2024. The employee pays 1% at 1,500 and below.
- Withholding tax: BIR Annex E of RR 11-2018, in force since January 2023.
"""
from decimal import ROUND_DOWN, ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")

# (taxable pay from, tax on that much, percent on the rest), the highest first.
_MONTHLY_TAX = [(666667, "183541.80", "35"), (166667, "33541.80", "30"), (66667, "8541.80", "25"),
                (33333, "1875.00", "20"), (20833, "0.00", "15")]
# The BIR's own semi-monthly table. Its fixed amounts are not exactly half of the monthly ones.
_SEMI_MONTHLY_TAX = [(333333, "91770.70", "35"), (83333, "16770.70", "30"), (33333, "4270.70", "25"),
                     (16667, "937.50", "20"), (10417, "0.00", "15")]


def cents(value):
    return value.quantize(CENT, ROUND_HALF_UP)


# The official rates, as text so they can be stored. A school may keep its own copy with some of them changed.
OFFICIAL = {
    "sss_employee": "5", "sss_employer": "10", "sss_min_credit": "5000", "sss_max_credit": "35000",  # percent of the salary credit
    "philhealth": "5", "philhealth_floor": "10000", "philhealth_ceiling": "100000",  # percent of the salary, half each
    "pagibig_employee": "2", "pagibig_employer": "2", "pagibig_ceiling": "10000",
    "tax_monthly": [[str(v) for v in row] for row in sorted(_MONTHLY_TAX)],  # [from, tax on that much, percent on the rest]
    "tax_semi_monthly": [[str(v) for v in row] for row in sorted(_SEMI_MONTHLY_TAX)],
}


def _within(value, low, high):
    return max(Decimal(low), min(value, Decimal(high)))


def _percent(value, rate):
    return cents(value * Decimal(rate) / 100)


def salary_credit(salary, table=OFFICIAL):
    """The SSS monthly salary credit: the nearest 500, where 5,250 already counts as 5,500."""
    return _within((salary + 250) // 500 * 500, table["sss_min_credit"], table["sss_max_credit"])


def contributions(salary, table=OFFICIAL):
    """For one month of this monthly salary: what the employee pays and what the school adds."""
    credit = salary_credit(salary, table)
    philhealth = _percent(_within(salary, table["philhealth_floor"], table["philhealth_ceiling"]), table["philhealth"])
    fund = min(salary, Decimal(table["pagibig_ceiling"]))
    low = salary <= 1500  # Pag-IBIG takes 1% at most from so small a salary
    return {
        "sss": _percent(credit, table["sss_employee"]),
        "sss_employer": _percent(credit, table["sss_employer"]) + (10 if credit < 15000 else 30),  # with the Employees' Compensation premium
        "philhealth": cents(philhealth / 2),
        "philhealth_employer": philhealth - cents(philhealth / 2),
        "pagibig": _percent(fund, min(Decimal(table["pagibig_employee"]), 1) if low else table["pagibig_employee"]),
        "pagibig_employer": _percent(fund, table["pagibig_employer"]),
    }


def share(amount, part):
    """The part of a monthly amount that falls in this payroll. The two halves always add up to the whole."""
    first = (amount / 2).quantize(CENT, ROUND_DOWN)
    return {"First half": first, "Second half": amount - first, "Whole month": amount}[part]


def withholding_tax(taxable, part, table=OFFICIAL):
    rows = table["tax_monthly" if part == "Whole month" else "tax_semi_monthly"]
    for start, fixed, percent in sorted(rows, key=lambda r: Decimal(r[0]), reverse=True):
        if taxable >= Decimal(start):
            return cents(Decimal(fixed) + (taxable - Decimal(start)) * Decimal(percent) / 100)
    return ZERO
