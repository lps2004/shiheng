"""B 食堂 28 天菜单报告 slice.

The canteen slice has its own domain models, solver, independent verifier and
report builder. It reuses only the read-only food/recipe catalog and prices.
"""

from __future__ import annotations