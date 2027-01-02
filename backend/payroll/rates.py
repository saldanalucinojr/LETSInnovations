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

# (taxable pay from, tax on that much, rate on the rest), the highest first.
_MONTHLY_TAX = [(666667, "183541.80", "0.35"), (166667, "33541.80", "0.30"), (66667, "8541.80", "0.25"),
                (33333, "1875.00", "0.20"), (20833, "0.00", "0.15")]
# The BIR's own semi-monthly table. Its fixed amounts are not exactly half of the monthly ones.
_SEMI_MONTHLY_TAX = [(333333, "91770.70", "0.35"), (83333, "16770.70", "0.30"), (33333, "4270.70", "0.25"),
                     (16667, "937.50", "0.20"), (10417, "0.00", "0.15")]


def cents(value):
    return value.quantize(CENT, ROUND_HALF_UP)


def _within(value, low, high):
    return max(Decimal(low), min(value, Decimal(high)))


def salary_credit(salary):
    """The SSS monthly salary credit: the nearest 500, where 5,250 already counts as 5,500."""
    return _within((salary + 250) // 500 * 500, 5000, 35000)


def contributions(salary):
    """For one month of this monthly salary: what the employee pays and what the school adds."""
    credit = salary_credit(salary)
    philhealth = cents(_within(salary, 10000, 100000) * Decimal("0.05"))
    fund = min(salary, Decimal(10000))
    return {
        "sss": cents(credit * Decimal("0.05")),
        "sss_employer": cents(credit * Decimal("0.10")) + (10 if credit < 15000 else 30),  # with the Employees' Compensation premium
        "philhealth": cents(philhealth / 2),
        "philhealth_employer": philhealth - cents(philhealth / 2),
        "pagibig": cents(fund * Decimal("0.01" if salary <= 1500 else "0.02")),
        "pagibig_employer": cents(fund * Decimal("0.02")),
    }


def daily_rate(salary, work_days):
    """Not rounded: only the amounts made from it are."""
    return salary * 12 / work_days


def overtime_pay(salary, work_days, hours):
    """An ordinary work day: the hourly rate and 25% more."""
    return cents(daily_rate(salary, work_days) / 8 * Decimal("1.25") * hours)


def absence_cut(salary, work_days, days):
    return cents(daily_rate(salary, work_days) * days)


def share(amount, part):
    """The part of a monthly amount that falls in this payroll. The two halves always add up to the whole."""
    first = (amount / 2).quantize(CENT, ROUND_DOWN)
    return {"First half": first, "Second half": amount - first, "Whole month": amount}[part]


def withholding_tax(taxable, part):
    for start, fixed, rate in _MONTHLY_TAX if part == "Whole month" else _SEMI_MONTHLY_TAX:
        if taxable >= start:
            return cents(Decimal(fixed) + (taxable - start) * Decimal(rate))
    return ZERO
