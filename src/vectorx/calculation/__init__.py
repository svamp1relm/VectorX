"""Calculation contour (stage 3): versioned product methods after taxes,
fees and spreads with an explicit horizon and amount. Decimal-only
(ADR-NEXT-04); library-first — no FastAPI/SQLAlchemy dependencies.
"""

from vectorx.calculation.result import CalcStatus, CalculationResult

__all__ = ["CalcStatus", "CalculationResult"]
