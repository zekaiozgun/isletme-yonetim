"""Yavrulama Aralığı (Calving Interval) saf hesaplama birim testleri."""

import uuid
from datetime import date

from app.modules.reports.service import (
    _build_calving_interval_rows,
    _collapse_twin_dates,
)


def test_collapse_twin_dates_merges_same_day_and_midnight_twins() -> None:
    dates = [
        date(2025, 4, 10),
        date(2025, 4, 10),  # ayni gun ikiz
        date(2025, 4, 11),  # gece yarisi ertesi gune sarkan ucuz/ikiz
        date(2026, 4, 20),
    ]
    assert _collapse_twin_dates(dates) == [date(2025, 4, 10), date(2026, 4, 20)]


def test_only_invalid_abortion_interval_produces_no_summary_row() -> None:
    """6422/8383 ornegi: 226 gunluk atik/abort araligi uyari olarak isaretlenir
    ancak gecerli baska inek yoksa Suru Ortalamasi satiri uretilmez."""
    dam_id = uuid.uuid4()
    rows = _build_calving_interval_rows(
        {dam_id: [date(2026, 5, 8), date(2026, 12, 20)]},
        {dam_id: ("6422/8383", None)},
    )
    assert len(rows) == 1
    assert rows[0].is_summary is False
    assert rows[0].interval_days == 226
    assert rows[0].is_valid_interval is False
    assert rows[0].status_note is not None
    assert "Geçersiz" in rows[0].status_note


def test_mixed_valid_and_invalid_dams_exclude_invalid_from_herd_average() -> None:
    dam_normal = uuid.uuid4()
    dam_long = uuid.uuid4()
    dam_abortion = uuid.uuid4()

    rows = _build_calving_interval_rows(
        {
            dam_normal: [date(2025, 1, 1), date(2026, 1, 1)],  # 365 gun
            dam_long: [date(2024, 10, 1), date(2025, 12, 20)],  # 445 gun
            dam_abortion: [date(2026, 5, 8), date(2026, 12, 20)],  # 226 gun (haric)
        },
        {
            dam_normal: ("TR-1001", "Normal"),
            dam_long: ("TR-1002", "Uzun"),
            dam_abortion: ("6422/8383", None),
        },
    )

    summary = rows[0]
    assert summary.is_summary is True
    # (365 + 445) / 2 = 405 (226 gunluk kayit ortalamaya katilmadi!)
    assert summary.interval_days == 405
    assert summary.calving_count == 2
    assert summary.status_note == "2 geçerli inek (1 geçersiz kayıt hariç)"

    by_tag = {r.tag_number: r for r in rows[1:]}
    assert by_tag["TR-1001"].is_valid_interval is True
    assert by_tag["TR-1001"].status_note == "Normal"
    assert by_tag["TR-1002"].is_valid_interval is True
    assert by_tag["TR-1002"].status_note == "Uzun (>400 gün)"
    assert by_tag["6422/8383"].is_valid_interval is False
