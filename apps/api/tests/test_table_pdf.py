"""Tablo PDF HTML/CSS uretimi icin birim testleri (weasyprint gerekmez)."""

from app.modules.pdf_export.schemas import PdfColumnSpec, PdfTableRequest
from app.modules.pdf_export.service import _build_table_html


def test_health_events_table_uses_landscape_and_wraps_medications_and_notes():
    req = PdfTableRequest(
        title="Sağlık Olayları Raporu",
        period="Dönem: 01/12/2026 - 21/12/2026",
        columns=[
            PdfColumnSpec(label="#", width="narrow"),
            PdfColumnSpec(label="Küpe No", width="narrow"),
            PdfColumnSpec(label="Tarih", width="narrow"),
            PdfColumnSpec(label="Olay Tipi", width="narrow"),
            PdfColumnSpec(label="Hastalık/Tanı", width="wide"),
            PdfColumnSpec(label="İlaçlar", width="wide"),
            PdfColumnSpec(label="Veteriner Notu", width="wide"),
        ],
        rows=[
            [
                "1",
                "TR3400123456",
                "20/12/2026",
                "Tedavi",
                "Solunum Yolu Enfeksiyonu",
                "Oxytetracycline (20 ml), Flunixin (10 ml), Vitamin AD3E (10 ml)",
                "3 gün boyunca sabah akşam kontrol edilecek, ateş düşmezse tekrar bakılacak.",
            ]
        ],
    )
    html_doc = _build_table_html(req)
    assert "size: A4 landscape" in html_doc
    assert '<table class="full-width">' in html_doc
    assert 'td.narrow, th.narrow { white-space: nowrap' not in html_doc
    assert '<td class="wide">Oxytetracycline (20 ml)' in html_doc


def test_narrow_column_with_long_text_auto_wraps_instead_of_overflowing():
    req = PdfTableRequest(
        title="Test Raporu",
        columns=[
            PdfColumnSpec(label="#", width="narrow"),
            PdfColumnSpec(label="Uzun Alan", width="narrow"),
            PdfColumnSpec(label="Not", width="wide"),
        ],
        rows=[
            ["1", "Çok uzun tek satıra sığmayacak bir metin değeri", "Sağ sütun"],
        ],
    )
    html_doc = _build_table_html(req)
    assert '<td class="narrow">1</td>' in html_doc
    assert '<td class="wrap">Çok uzun tek satıra sığmayacak bir metin değeri</td>' in html_doc
    assert '<td class="wide">Sağ sütun</td>' in html_doc


def test_compact_table_stays_portrait_a4():
    req = PdfTableRequest(
        title="Sürü Genel Maliyet-Gelir Özeti",
        columns=[
            PdfColumnSpec(label="#", width="narrow"),
            PdfColumnSpec(label="Kalem", width="narrow"),
            PdfColumnSpec(label="Tutar (TL)", width="narrow"),
            PdfColumnSpec(label="Tutar ($)", width="narrow"),
        ],
        rows=[["1", "Yem", "12.500 TL", "$350"]],
    )
    html_doc = _build_table_html(req)
    assert "size: A4;" in html_doc
    assert "landscape" not in html_doc


def test_very_wide_table_uses_compact_font_and_landscape():
    cols = [PdfColumnSpec(label=f"Sütun {i}", width="narrow") for i in range(14)]
    req = PdfTableRequest(
        title="Hayvan Kârlılık Raporu",
        columns=cols,
        rows=[[str(i) for i in range(14)]],
    )
    html_doc = _build_table_html(req)
    assert "size: A4 landscape" in html_doc
    assert "font-size: 7.5pt" in html_doc
