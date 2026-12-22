"""Kronolojik (eksiye dusmeyen) yem stogu hesaplama birim testleri."""

from datetime import date

from app.modules.reports.service import _compute_non_negative_stock_kg


def test_feed_stock_floors_at_zero_when_depleted() -> None:
    purchases = {date(2026, 1, 1): 100.0}
    consumed = {
        date(2026, 1, 1): 40.0,
        date(2026, 1, 2): 50.0,
        date(2026, 1, 3): 60.0,  # teorik tuketim stogu asiyor
    }
    assert _compute_non_negative_stock_kg(purchases, consumed) == 0.0


def test_new_purchase_after_depletion_starts_from_zero_not_negative() -> None:
    purchases = {
        date(2026, 1, 1): 100.0,
        date(2026, 1, 10): 500.0,
    }
    consumed = {
        date(2026, 1, 2): 100.0,
        date(2026, 1, 3): 100.0,  # stok 0'da kalir, -100 birikmez
        date(2026, 1, 4): 100.0,  # stok 0'da kalir
        date(2026, 1, 10): 50.0,  # yeni alim gunu tuketimi
    }
    # 500 - 50 = 450 (eski teorik acik yeni alimdan dusulmez)
    assert _compute_non_negative_stock_kg(purchases, consumed) == 450.0
