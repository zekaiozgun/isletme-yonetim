"""Salt okunur (read-only) ve kişisel veriden arındırılmış sürü asistanı araçları.

GÜVENLİK İLKESİ:
- Hiçbir araç veritabanına yazma/silme/güncelleme yapmaz.
- Kullanıcılar (users), şifreler, oturumlar, audit logları ve müşteri/alıcı
  ad-soyadları (buyer_name vb.) hiçbir zaman yapay zekaya gönderilmez.
- Yalnızca anonim/operasyonel sürü kayıtları (küpe no, ırk, yaş, padok,
  tartım, üreme, sağlık, yem/rasyon ve özet rakamlar) döndürülür.
"""

import re
import uuid
from collections import Counter
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from pydantic import BaseModel
from sqlalchemy import func, or_, select, text
from sqlalchemy.orm import Session, joinedload

from app.core.date_utils import today_istanbul
from app.modules.ai_assistant.schemas import SuggestedLink
from app.modules.animal import service as animal_service
from app.modules.animal.models import Animal
from app.modules.animal.schemas import PedigreeNodeRead
from app.modules.breeding.models import BreedingEvent, PregnancyCheck
from app.modules.genetic_resource.models import Sire
from app.modules.health.models import HealthEvent, HealthEventMedication
from app.modules.pen.models import PenAssignment
from app.modules.reports import service as report_service
from app.modules.weight.models import WeightRecord

SENSITIVE_KEYS = frozenset(
    {
        "buyer_name",
        "username",
        "full_name",
        "password",
        "password_hash",
        "email",
        "phone",
        "tax_no",
        "address",
        "token_version",
        "source_farm_name",
    }
)

MAX_SQL_ROWS = 100

ALLOWED_SQL_TABLES = frozenset(
    {
        "animal_evaluations",
        "animal_statuses",
        "animals",
        "birth_types",
        "breeding_events",
        "breeds",
        "death_reasons",
        "deaths",
        "diseases",
        "disposal_methods",
        "dosage_units",
        "entry_sources",
        "evaluation_directions",
        "evaluation_priorities",
        "evaluation_reasons",
        "exchange_rates",
        "expense_categories",
        "feed_items",
        "feed_purchases",
        "feed_types",
        "feed_units",
        "genders",
        "general_expenses",
        "growth_valuation_checkpoints",
        "health_event_medications",
        "health_event_types",
        "health_events",
        "horn_statuses",
        "litter_types",
        "medication_types",
        "medications",
        "pen_assignment_reasons",
        "pen_assignments",
        "pen_rations",
        "pen_types",
        "pens",
        "pregnancy_check_methods",
        "pregnancy_checks",
        "pregnancy_results",
        "ration_item_scopes",
        "ration_items",
        "sale_types",
        "sales",
        "semen_batches",
        "service_methods",
        "sires",
        "weighing_methods",
        "weight_records",
    }
)

FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b(insert|update|delete|drop|alter|truncate|create|replace|grant|revoke|"
    r"copy|execute|exec|call|do|set|reset|vacuum|analyze|lock|listen|notify|"
    r"prepare|deallocate|into|pg_read_file|pg_ls_dir|lo_import|lo_export|dblink)\b",
    re.IGNORECASE,
)

FORBIDDEN_SQL_IDENTIFIERS = re.compile(
    r"\b(users|audit_logs|buyers|source_farms|alembic_version|information_schema|"
    r"pg_catalog|pg_class|pg_tables|pg_roles|pg_user|pg_shadow|pg_stat_\w+|"
    r"password|password_hash|token_version|buyer_name|source_farm_name|tax_no|phone|address)\b",
    re.IGNORECASE,
)

_CTE_NAME_RE = re.compile(r"(?:\bwith\b|,)\s*([a-z_][a-z0-9_]*)\s+as\s*\(", re.IGNORECASE)
_TABLE_REF_RE = re.compile(r"\b(?:from|join)\s+(?:([a-z_][a-z0-9_]*)\.)?([a-z_][a-z0-9_]*)\b", re.IGNORECASE)


def _to_plain(obj: Any) -> Any:
    """Pydantic / UUID / Decimal / date nesnelerini JSON-uyumlu sade tiplere çevirir
    ve olası kişisel/hassas anahtarları derinlemesine temizler."""
    if isinstance(obj, BaseModel):
        return _to_plain(obj.model_dump(mode="json"))
    if isinstance(obj, dict):
        return {
            k: _to_plain(v)
            for k, v in obj.items()
            if k not in SENSITIVE_KEYS
        }
    if isinstance(obj, (list, tuple)):
        return [_to_plain(item) for item in obj]
    if isinstance(obj, uuid.UUID):
        return str(obj)
    if isinstance(obj, Decimal):
        return float(obj)
    if isinstance(obj, (datetime, date)):
        return obj.isoformat()
    return obj


def _clamp_days(days: Any, default: int = 90, max_days: int = 730) -> int:
    try:
        val = int(days)
    except (TypeError, ValueError):
        return default
    return max(1, min(val, max_days))


def _date_window(days: int) -> tuple[date, date]:
    end = today_istanbul()
    start = end - timedelta(days=days)
    return start, end


# --- Araç Fonksiyonları (Her biri (veri, önerilen_linkler) döndürür) ---


def _calving_interval_summary(db: Session) -> dict[str, Any]:
    rows = report_service.list_calving_intervals(db)
    summary = next((r for r in rows if r.is_summary), None)
    dam_rows = [r for r in rows if not r.is_summary]
    valid_rows = [r for r in dam_rows if r.is_valid_interval]
    invalid_count = len(dam_rows) - len(valid_rows)
    if summary is None:
        note = (
            "Yazılımda Yavrulama Aralığı (Calving Interval) hesaplaması mevcuttur; "
            "ancak şu an sürünüzde en az iki normal doğumu tamamlanmış inek bulunmadığı için "
            "ortalama henüz oluşmamıştır. İlk normal ikinci doğumlar kaydedildiğinde otomatik hesaplanacaktır."
        )
    else:
        note = f"{len(valid_rows)} geçerli ineğin son iki normal doğumu üzerinden hesaplanmıştır."
    return {
        "average_calving_interval_days": summary.interval_days if summary else None,
        "valid_cow_count": len(valid_rows),
        "invalid_excluded_count": invalid_count,
        "note": note,
    }


def tool_get_herd_overview(db: Session, _args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    dashboard = report_service.get_dashboard_summary(db)
    inventory = report_service.get_herd_inventory(db)
    status_summary = report_service.list_herd_status_summary(db)
    pens = report_service.list_pen_occupancy(db)
    data = {
        "as_of_date": today_istanbul().isoformat(),
        "dashboard_summary": _to_plain(dashboard),
        "calving_interval_summary": _calving_interval_summary(db),
        "herd_inventory": _to_plain(inventory),
        "herd_status_summary": _to_plain(status_summary),
        "pen_occupancy": _to_plain(pens),
    }
    links = [
        SuggestedLink(label="Günlük Özeti Aç", href="/dashboard"),
        SuggestedLink(label="Sürü Envanteri Raporu", href="/reports/herd-inventory"),
    ]
    return data, links


def tool_search_animal_detail(db: Session, args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    raw_query = str(args.get("query") or "").strip()
    if not raw_query:
        return {"error": "Aramak için küpe numarası (veya son 4 hanesi) ya da hayvan adı gerekli."}, []

    pattern = f"%{raw_query}%"
    animals = list(
        db.scalars(
            select(Animal)
            .options(
                joinedload(Animal.breed),
                joinedload(Animal.gender),
                joinedload(Animal.status),
                joinedload(Animal.death_reason),
            )
            .where(or_(Animal.tag_number.ilike(pattern), Animal.name.ilike(pattern)))
            .order_by(Animal.tag_number)
            .limit(5)
        ).all()
    )

    if not animals:
        return {"query": raw_query, "matches": [], "message": "Bu küpe veya isimle eşleşen hayvan bulunamadı."}, []

    results: list[dict[str, Any]] = []
    links: list[SuggestedLink] = []

    for animal in animals:
        # Güncel padok
        current_pen = db.scalars(
            select(PenAssignment)
            .options(joinedload(PenAssignment.pen))
            .where(PenAssignment.animal_id == animal.id, PenAssignment.removed_date.is_(None))
            .order_by(PenAssignment.assigned_date.desc())
            .limit(1)
        ).first()

        # Son 5 tartım
        weights = list(
            db.scalars(
                select(WeightRecord)
                .where(WeightRecord.animal_id == animal.id)
                .order_by(WeightRecord.weigh_date.desc())
                .limit(5)
            ).all()
        )

        # Son 5 sağlık olayı
        health_events = list(
            db.scalars(
                select(HealthEvent)
                .options(
                    joinedload(HealthEvent.event_type),
                    joinedload(HealthEvent.disease),
                    joinedload(HealthEvent.medications).joinedload(HealthEventMedication.medication),
                )
                .where(HealthEvent.animal_id == animal.id)
                .order_by(HealthEvent.event_date.desc())
                .limit(5)
            )
            .unique()
            .all()
        )

        # Son 3 tohumlama ve gebelik kontrolü
        breedings = list(
            db.scalars(
                select(BreedingEvent)
                .options(joinedload(BreedingEvent.service_method))
                .where(BreedingEvent.dam_id == animal.id)
                .order_by(BreedingEvent.service_date.desc())
                .limit(3)
            ).all()
        )
        breeding_rows: list[dict[str, Any]] = []
        for be in breedings:
            latest_check = db.scalars(
                select(PregnancyCheck)
                .options(joinedload(PregnancyCheck.result))
                .where(PregnancyCheck.breeding_event_id == be.id)
                .order_by(PregnancyCheck.check_date.desc())
                .limit(1)
            ).first()
            breeding_rows.append(
                {
                    "service_date": be.service_date.isoformat(),
                    "method": be.service_method.name if be.service_method else None,
                    "pregnancy_check_date": latest_check.check_date.isoformat() if latest_check else None,
                    "pregnancy_result": latest_check.result.name if (latest_check and latest_check.result) else "Kontrol bekleniyor",
                }
            )

        # Yavru sayısı
        offspring_count = (
            db.scalar(select(func.count()).select_from(Animal).where(Animal.mother_id == animal.id)) or 0
        )

        results.append(
            {
                "tag_number": animal.tag_number,
                "name": animal.name,
                "status": animal.status.name if animal.status else None,
                "status_date": animal.status_date.isoformat() if animal.status_date else None,
                "gender": animal.gender.name if animal.gender else None,
                "breed": animal.breed.name if animal.breed else None,
                "birth_date": animal.birth_date.isoformat() if animal.birth_date else None,
                "age_months": animal.age_months,
                "current_pen": (
                    f"{current_pen.pen.code} - {current_pen.pen.name}"
                    if (current_pen and current_pen.pen)
                    else None
                ),
                "offspring_count": offspring_count,
                "recent_weights": [
                    {"date": w.weigh_date.isoformat(), "weight_kg": float(w.weight_kg)}
                    for w in weights
                ],
                "recent_health_events": [
                    {
                        "date": he.event_date.isoformat(),
                        "type": he.event_type.name if he.event_type else None,
                        "disease": he.disease.name if he.disease else None,
                        "medications": [m.medication.name for m in he.medications if m.medication],
                    }
                    for he in health_events
                ],
                "recent_breedings": breeding_rows,
            }
        )
        links.append(SuggestedLink(label=f"{animal.tag_number} Profilini Aç", href=f"/animals/{animal.id}/profile"))

    return {"query": raw_query, "match_count": len(results), "animals": results}, links


def tool_get_breeding_and_pregnancy_report(
    db: Session, _args: dict[str, Any]
) -> tuple[dict[str, Any], list[SuggestedLink]]:
    bred = report_service.list_bred_animals(db)
    candidates = report_service.list_breeding_candidates(db)
    start, end = _date_window(365)
    recent_checks = report_service.list_pregnancy_check_results(db, start, end)
    pregnancy_losses = [c for c in recent_checks if c.is_pregnancy_loss]
    data = {
        "as_of_date": today_istanbul().isoformat(),
        "bred_animals_count": len(bred),
        "bred_animals": _to_plain(bred[:40]),
        "breeding_candidates_count": len(candidates),
        "breeding_candidates": _to_plain(candidates[:30]),
        "calving_interval_summary": _calving_interval_summary(db),
        "recent_pregnancy_losses_365d_count": len(pregnancy_losses),
        "recent_pregnancy_losses_365d": _to_plain(pregnancy_losses[:25]),
    }
    links = [
        SuggestedLink(label="Gebe / Tohumlanmış Hayvanlar", href="/reports/bred-animals"),
        SuggestedLink(label="Gebelik Kontrol Sonuçları ve Kayıplar", href="/reports/pregnancy-check-results"),
        SuggestedLink(label="Yavrulama Aralığı Raporu", href="/reports/calving-intervals"),
    ]
    return data, links


def tool_get_health_report(db: Session, args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    days = _clamp_days(args.get("days"), default=90)
    start, end = _date_window(days)
    withdrawals = report_service.list_active_withdrawal_periods(db)
    events = report_service.list_health_events(db, start, end)

    disease_counts = Counter(e.disease_name or "Belirtilmemiş" for e in events)
    type_counts = Counter(e.event_type_name or "Diğer" for e in events)

    data = {
        "period": {"start_date": start.isoformat(), "end_date": end.isoformat(), "days": days},
        "active_withdrawal_count": len(withdrawals),
        "active_withdrawals": _to_plain(withdrawals[:30]),
        "health_events_count": len(events),
        "by_disease": dict(disease_counts.most_common(15)),
        "by_event_type": dict(type_counts.most_common(10)),
        "recent_events": _to_plain(events[:35]),
    }
    links = [
        SuggestedLink(label="Sağlık Olayları Raporu", href="/reports/health-events"),
        SuggestedLink(label="Aktif İlaç Arınma Süreleri", href="/reports/withdrawal-periods"),
    ]
    return data, links


def tool_get_weight_and_growth_report(db: Session, args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    days = _clamp_days(args.get("days"), default=90)
    start, end = _date_window(days)
    rows = report_service.list_weight_gains(db, start, end)
    adg_values = [float(r.adg_kg) for r in rows if r.adg_kg is not None]
    sorted_by_adg = sorted(
        [r for r in rows if r.adg_kg is not None],
        key=lambda r: float(r.adg_kg or 0),
        reverse=True,
    )
    data = {
        "period": {"start_date": start.isoformat(), "end_date": end.isoformat(), "days": days},
        "measured_animals_count": len(rows),
        "average_adg_kg": round(sum(adg_values) / len(adg_values), 3) if adg_values else None,
        "top_15_by_adg": _to_plain(sorted_by_adg[:15]),
        "lowest_10_by_adg": _to_plain(sorted_by_adg[-10:]) if len(sorted_by_adg) > 15 else [],
    }
    links = [SuggestedLink(label="Canlı Ağırlık Artışı (GCA) Raporu", href="/reports/weight-gains")]
    return data, links


def tool_get_pen_and_feed_report(db: Session, _args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    pens = report_service.list_pen_occupancy(db)
    stock = report_service.list_feed_stock_status(db, None)
    runway = report_service.list_feed_stock_runway(db, None)
    ration_cost = report_service.list_daily_ration_cost(db, None)
    data = {
        "as_of_date": today_istanbul().isoformat(),
        "pen_occupancy": _to_plain(pens),
        "feed_stock_status": _to_plain(stock),
        "feed_stock_runway": _to_plain(runway),
        "daily_ration_cost": _to_plain(ration_cost),
    }
    links = [
        SuggestedLink(label="Padok Doluluk Raporu", href="/reports/pen-occupancy"),
        SuggestedLink(label="Yem Stok Yeterlilik (Gün)", href="/reports/feed-stock-runway"),
        SuggestedLink(label="Günlük Rasyon Maliyeti", href="/reports/daily-ration-cost"),
    ]
    return data, links


def tool_get_herd_exits_and_flow_report(db: Session, args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    days = _clamp_days(args.get("days"), default=90)
    start, end = _date_window(days)
    flow = report_service.list_herd_flow(db, start, end)
    deaths = report_service.list_death_losses(db, start, end)
    sales = report_service.list_sales_report(db, start, end)
    # _to_plain buyer_name alanını otomatik temizler.
    data = {
        "period": {"start_date": start.isoformat(), "end_date": end.isoformat(), "days": days},
        "herd_flow": _to_plain(flow),
        "deaths_count": len(deaths),
        "deaths": _to_plain(deaths[:30]),
        "sales_count": len(sales),
        "sales_anonymized": _to_plain(sales[:30]),
    }
    links = [
        SuggestedLink(label="Sürü Hareketleri", href="/reports/herd-flow"),
        SuggestedLink(label="Satış Raporu", href="/reports/sales"),
        SuggestedLink(label="Ölüm Kayıpları", href="/reports/deaths"),
    ]
    return data, links


def tool_get_genetic_and_performance_report(
    db: Session, _args: dict[str, Any]
) -> tuple[dict[str, Any], list[SuggestedLink]]:
    genetic = report_service.list_genetic_composition(db)
    mothers = report_service.list_mother_performance(db)
    sires = report_service.list_sire_performance(db)
    data = {
        "genetic_composition": _to_plain(genetic),
        "top_mothers": _to_plain(mothers[:15]),
        "top_sires": _to_plain(sires[:15]),
    }
    links = [
        SuggestedLink(label="Irk / Genetik Dağılım", href="/reports/genetic-composition"),
        SuggestedLink(label="Anne Performansı", href="/reports/mother-performance"),
        SuggestedLink(label="Boğa Performansı", href="/reports/sire-performance"),
    ]
    return data, links


def tool_get_financial_summary(db: Session, args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    days = _clamp_days(args.get("days"), default=90)
    start, end = _date_window(days)
    cost_summary = report_service.list_herd_cost_summary(db, start, end)
    monthly_expenses = report_service.list_monthly_expense_summary(db, start, end)
    profit_loss = report_service.get_herd_profit_loss(db, start, end)
    data = {
        "period": {"start_date": start.isoformat(), "end_date": end.isoformat(), "days": days},
        "herd_cost_summary": _to_plain(cost_summary),
        "monthly_expense_summary": _to_plain(monthly_expenses),
        "herd_profit_loss": _to_plain(profit_loss),
    }
    links = [
        SuggestedLink(label="Sürü Kâr / Zarar Özeti", href="/reports/herd-profit-loss"),
        SuggestedLink(label="Aylık Gider Özeti", href="/reports/monthly-expense-summary"),
    ]
    return data, links


def _collect_ancestors(node: PedigreeNodeRead | None, depth: int = 0) -> dict[str, dict[str, Any]]:
    """Soy ağacındaki tüm ataları (kendisi=0, ebeveyn=1, büyükanne/baba=2, ...) toplar."""
    found: dict[str, dict[str, Any]] = {}
    if node is None:
        return found

    key: str | None = None
    if node.animal_id is not None:
        key = f"animal:{node.animal_id}"
    elif node.tag_number:
        key = f"tag:{node.tag_number.strip().upper()}"
    elif node.name and not node.is_placeholder:
        key = f"name:{node.name.strip().upper()}"

    if key is not None:
        existing = found.get(key)
        if existing is None or depth < existing["generation"]:
            found[key] = {
                "generation": depth,
                "tag_number": node.tag_number,
                "name": node.name,
            }

    for parent in (node.mother, node.father):
        if parent is None:
            continue
        for p_key, p_info in _collect_ancestors(parent, depth + 1).items():
            if p_key not in found or p_info["generation"] < found[p_key]["generation"]:
                found[p_key] = p_info
    return found


def _compare_pedigrees(
    dam_ancestors: dict[str, dict[str, Any]],
    sire_ancestors: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    common: list[dict[str, Any]] = []
    min_combined_depth: int | None = None

    for key, d_info in dam_ancestors.items():
        if key not in sire_ancestors:
            continue
        s_info = sire_ancestors[key]
        combined = d_info["generation"] + s_info["generation"]
        if min_combined_depth is None or combined < min_combined_depth:
            min_combined_depth = combined
        common.append(
            {
                "tag_number": d_info["tag_number"] or s_info["tag_number"],
                "name": d_info["name"] or s_info["name"],
                "dam_side_generation": d_info["generation"],
                "sire_side_generation": s_info["generation"],
            }
        )

    dam_known_parents = sum(1 for v in dam_ancestors.values() if v["generation"] == 1)
    sire_known_parents = sum(1 for v in sire_ancestors.values() if v["generation"] == 1)

    if common:
        risk = "YUKSEK_RISK" if (min_combined_depth is not None and min_combined_depth <= 3) else "DIKKAT"
    elif dam_known_parents == 0 and sire_known_parents == 0:
        risk = "SOY_BILGISI_EKSIK"
    else:
        risk = "ORTAK_ATA_YOK"

    return {
        "risk_level": risk,
        "common_ancestors": common[:6],
        "dam_known_parents_count": dam_known_parents,
        "sire_known_parents_count": sire_known_parents,
    }


def tool_check_animal_kinship(db: Session, args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    """Bir hayvanın soy kütüğünü (4 kuşak) belirli bir boğa/hayvanla veya
    katalogdaki kayıtlı boğalarla karşılaştırarak akrabalık durumunu inceler."""
    animal_q = str(args.get("animal_query") or "").strip()
    sire_q = str(args.get("candidate_sire_query") or "").strip()
    if not animal_q:
        return {"error": "Akrabalık kontrolü için en az bir hayvan küpe numarası veya adı belirtilmelidir."}, []

    dam = db.scalars(
        select(Animal)
        .where(or_(Animal.tag_number.ilike(f"%{animal_q}%"), Animal.name.ilike(f"%{animal_q}%")))
        .order_by(Animal.tag_number)
        .limit(1)
    ).first()
    if dam is None:
        return {"animal_query": animal_q, "error": "Bu küpe veya isimle eşleşen hayvan bulunamadı."}, []

    dam_tree = animal_service.get_pedigree_tree(db, dam.id, generations=4)
    dam_ancestors = _collect_ancestors(dam_tree, depth=0)
    links = [SuggestedLink(label=f"{dam.tag_number} Soy Kütüğü / Profili", href=f"/animals/{dam.id}/profile")]

    comparisons: list[dict[str, Any]] = []

    if sire_q:
        sires = list(
            db.scalars(
                select(Sire)
                .options(joinedload(Sire.breed))
                .where(or_(Sire.registry_no.ilike(f"%{sire_q}%"), Sire.name.ilike(f"%{sire_q}%")))
                .limit(5)
            ).all()
        )
        for sire in sires:
            if sire.animal_id is not None:
                sire_tree = animal_service.get_pedigree_tree(db, sire.animal_id, generations=4)
            else:
                sire_tree = animal_service._pedigree_node_from_sire(sire, 4)
            sire_ancestors = _collect_ancestors(sire_tree, depth=0)
            comp = _compare_pedigrees(dam_ancestors, sire_ancestors)
            comparisons.append(
                {
                    "candidate_label": f"{sire.registry_no or ''} {sire.name or ''}".strip(),
                    "source": "Boğa Kataloğu",
                    **comp,
                }
            )

        if not sires:
            other = db.scalars(
                select(Animal)
                .where(or_(Animal.tag_number.ilike(f"%{sire_q}%"), Animal.name.ilike(f"%{sire_q}%")))
                .limit(1)
            ).first()
            if other is not None:
                other_tree = animal_service.get_pedigree_tree(db, other.id, generations=4)
                other_ancestors = _collect_ancestors(other_tree, depth=0)
                comp = _compare_pedigrees(dam_ancestors, other_ancestors)
                comparisons.append(
                    {
                        "candidate_label": f"{other.tag_number} {other.name or ''}".strip(),
                        "source": "Sürü Kaydı",
                        **comp,
                    }
                )
                links.append(SuggestedLink(label=f"{other.tag_number} Profilini Aç", href=f"/animals/{other.id}/profile"))
    else:
        sires = list(db.scalars(select(Sire).options(joinedload(Sire.breed)).order_by(Sire.name).limit(25)).all())
        for sire in sires:
            if sire.animal_id == dam.id:
                continue
            if sire.animal_id is not None:
                sire_tree = animal_service.get_pedigree_tree(db, sire.animal_id, generations=4)
            else:
                sire_tree = animal_service._pedigree_node_from_sire(sire, 4)
            sire_ancestors = _collect_ancestors(sire_tree, depth=0)
            comp = _compare_pedigrees(dam_ancestors, sire_ancestors)
            comparisons.append(
                {
                    "candidate_label": f"{sire.registry_no or ''} {sire.name or ''}".strip(),
                    "source": "Sürüdeki Boğa" if sire.animal_id else "Suni Tohumlama / Dış Boğa",
                    **comp,
                }
            )

    return {
        "animal": {"tag_number": dam.tag_number, "name": dam.name},
        "checked_generations": 4,
        "comparisons_count": len(comparisons),
        "comparisons": comparisons,
    }, links


def _validate_readonly_sql(raw_sql: str) -> str:
    """Yalnizca tek bir salt okunur SELECT/WITH sorgusuna ve izin verilen
    anonim suru tablolarina izin verir; hassas tablo/sutun ve yazma
    komutlarini kod seviyesinde reddeder."""
    sql = (raw_sql or "").strip()
    if not sql:
        raise ValueError("Boş SQL sorgusu çalıştırılamaz.")
    if sql.endswith(";"):
        sql = sql[:-1].strip()
    if ";" in sql:
        raise ValueError("Birden fazla SQL ifadesi çalıştırılamaz.")
    if "--" in sql or "/*" in sql or "*/" in sql:
        raise ValueError("SQL yorum işaretleri güvenlik nedeniyle desteklenmiyor.")
    if not re.match(r"^(select|with)\b", sql, re.IGNORECASE):
        raise ValueError("Yalnızca salt okunur SELECT sorgularına izin verilir.")
    if FORBIDDEN_SQL_KEYWORDS.search(sql):
        raise ValueError("Yalnızca salt okunur sorgulara izin verilir; yazma/sistem komutları engellendi.")
    if FORBIDDEN_SQL_IDENTIFIERS.search(sql):
        raise ValueError("Kullanıcı, log, alıcı veya kaynak işletme verileri gizlilik nedeniyle sorgulanamaz.")

    cte_names = {m.group(1).lower() for m in _CTE_NAME_RE.finditer(sql)}
    for schema_name, table_name in _TABLE_REF_RE.findall(sql):
        schema_clean = (schema_name or "").lower()
        table_clean = table_name.lower()
        if schema_clean and schema_clean != "public":
            raise ValueError(f"İzin verilmeyen şema: {schema_clean}")
        if table_clean in cte_names:
            continue
        if table_clean not in ALLOWED_SQL_TABLES:
            raise ValueError(f"Bu tablo salt okunur analiz kapsamında değil: {table_clean}")
    return sql


def tool_run_readonly_sql(db: Session, args: dict[str, Any]) -> tuple[dict[str, Any], list[SuggestedLink]]:
    raw_sql = str(args.get("sql") or "")
    try:
        clean_sql = _validate_readonly_sql(raw_sql)
    except ValueError as exc:
        return {"error": str(exc)}, []

    try:
        with db.begin_nested():
            if db.bind is not None and db.bind.dialect.name == "postgresql":
                db.execute(text("SET LOCAL TRANSACTION READ ONLY"))
                db.execute(text("SET LOCAL statement_timeout = '3000'"))
            result = db.execute(text(clean_sql))
            columns = list(result.keys())
            fetched = result.fetchmany(MAX_SQL_ROWS + 1)
            truncated = len(fetched) > MAX_SQL_ROWS
            rows = [
                _to_plain({col: val for col, val in zip(columns, row)})
                for row in fetched[:MAX_SQL_ROWS]
            ]
    except Exception as exc:
        return {"error": f"SQL sorgusu çalıştırılamadı: {str(exc)[:220]}"}, []

    return {
        "row_count": len(rows),
        "truncated": truncated,
        "columns": [c for c in columns if c not in SENSITIVE_KEYS],
        "rows": rows,
    }, []


TOOL_HANDLERS = {
    "get_herd_overview": tool_get_herd_overview,
    "search_animal_detail": tool_search_animal_detail,
    "check_animal_kinship": tool_check_animal_kinship,
    "get_breeding_and_pregnancy_report": tool_get_breeding_and_pregnancy_report,
    "get_health_report": tool_get_health_report,
    "get_weight_and_growth_report": tool_get_weight_and_growth_report,
    "get_pen_and_feed_report": tool_get_pen_and_feed_report,
    "get_herd_exits_and_flow_report": tool_get_herd_exits_and_flow_report,
    "get_genetic_and_performance_report": tool_get_genetic_and_performance_report,
    "get_financial_summary": tool_get_financial_summary,
    "run_readonly_sql": tool_run_readonly_sql,
}


GEMINI_FUNCTION_DECLARATIONS: list[dict[str, Any]] = [
    {
        "name": "get_herd_overview",
        "description": "Aktif sürünün genel özetini, toplam hayvan sayılarını, kategori/statü dağılımını, günlük dikkat edilmesi gerekenleri ve padok doluluk durumunu getirir.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "search_animal_detail",
        "description": "Belirli bir hayvanı küpe numarası (tam veya son 4 hane) ya da ismiyle arar; ırk, yaş, padok, son tartımlar, son sağlık olayları, gebelik/tohumlama ve yavru sayısını getirir.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "query": {
                    "type": "STRING",
                    "description": "Aranacak küpe numarası (veya son haneleri) ya da hayvan adı.",
                }
            },
            "required": ["query"],
        },
    },
    {
        "name": "check_animal_kinship",
        "description": "Tohumlama amaçlı akrabalık kontrolü yapar: bir hayvanın 4 kuşaklık soy kütüğünü belirli bir boğa/hayvanla veya boğa kataloğundaki kayıtlı boğalarla karşılaştırıp ortak ataları ve akrabalık riskini (YUKSEK_RISK, DIKKAT, ORTAK_ATA_YOK, SOY_BILGISI_EKSIK) döndürür.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "animal_query": {
                    "type": "STRING",
                    "description": "Kontrol edilecek dişi hayvanın (veya ilk hayvanın) küpe numarası, son haneleri ya da adı.",
                },
                "candidate_sire_query": {
                    "type": "STRING",
                    "description": "Opsiyonel: Karşılaştırılacak boğanın veya ikinci hayvanın küpe numarası/kayıt no/adı. Boş bırakılırsa katalogdaki tüm kayıtlı boğalarla karşılaştırır.",
                },
            },
            "required": ["animal_query"],
        },
    },
    {
        "name": "get_breeding_and_pregnancy_report",
        "description": "Gebe veya tohumlanmış hayvanları, tahmini doğum tarihlerini, tohumlama adaylarını, ortalama buzağılama aralığını (calving interval) ve son 1 yıldaki gebelik kayıplarını (atık / ölü doğum) getirir.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_health_report",
        "description": "Aktif ilaç arınma sürelerini ve son N gündeki sağlık olaylarını (hastalık dağılımı, kullanılan ilaçlar, son tedaviler) getirir.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "days": {
                    "type": "INTEGER",
                    "description": "Kaç gün geriye gidileceği (varsayılan 90, en fazla 730).",
                }
            },
        },
    },
    {
        "name": "get_weight_and_growth_report",
        "description": "Son N gündeki tartım kayıtlarına göre canlı ağırlık artışı (GCA/ADG) ortalamasını, en iyi ve en düşük performanslı hayvanları getirir.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "days": {
                    "type": "INTEGER",
                    "description": "Kaç gün geriye gidileceği (varsayılan 90, en fazla 730).",
                }
            },
        },
    },
    {
        "name": "get_pen_and_feed_report",
        "description": "Padok doluluk oranlarını, güncel yem stok durumunu, yemlerin kaç gün yeteceğini ve padok bazlı günlük rasyon maliyetlerini getirir.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_herd_exits_and_flow_report",
        "description": "Son N gündeki sürü giriş/çıkış hareketlerini, ölüm kayıplarını ve anonimleştirilmiş satış özetini getirir.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "days": {
                    "type": "INTEGER",
                    "description": "Kaç gün geriye gidileceği (varsayılan 90, en fazla 730).",
                }
            },
        },
    },
    {
        "name": "get_genetic_and_performance_report",
        "description": "Sürünün ırk/genetik dağılımını ve en başarılı anne ile boğa performans özetlerini getirir.",
        "parameters": {"type": "OBJECT", "properties": {}},
    },
    {
        "name": "get_financial_summary",
        "description": "Son N gündeki genel gider özeti, yem/sağlık maliyet özeti ve sürü kâr/zarar tablosunu getirir.",
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "days": {
                    "type": "INTEGER",
                    "description": "Kaç gün geriye gidileceği (varsayılan 90, en fazla 730).",
                }
            },
        },
    },
    {
        "name": "run_readonly_sql",
        "description": (
            "Özet raporlarda bulunmayan bireysel hayvan listeleri (küpe no, ölüm detayı, anne/baba, padok, tartım, sağlık, "
            "gebelik kaybı vb.) veya özel çapraz analizler için PostgreSQL üzerinde salt okunur tek bir SELECT sorgusu çalıştırır "
            "(en fazla 100 satır, gizlilik nedeniyle users/audit_logs/buyers/source_farms yasaktır). "
            "Ana tablolar: animals(id,tag_number,name,birth_date,birth_type_id,mother_id,father_sire_id,breed_id,gender_id,status_id,status_date,death_reason_id,entry_date,entry_value,note), "
            "animal_statuses(id,code,name) [AKTIF,OLDU,SATILDI,KESILDI,HATALI_GIRIS], "
            "breeds(id,code,name), genders(id,code,name) [DISI,ERKEK], birth_types(id,code,name), "
            "deaths(id,animal_id,death_date,death_reason_id,note), death_reasons(id,code,name), "
            "sales(id,animal_id,sale_date,sale_type_id,sale_weight_kg,carcass_weight_kg,total_amount,note), sale_types(id,code,name), "
            "breeding_events(id,dam_id,service_method_id,service_date,sire_animal_id,semen_batch_id,note), "
            "pregnancy_checks(id,breeding_event_id,dam_id,sire_id,check_date,method_id,result_id,note), pregnancy_results(id,code,name) [GEBE,BOS,SUPHELI,ATIK,OLU_DOGUM], "
            "sires(id,registry_no,name,breed_id,animal_id), weight_records(id,animal_id,weigh_date,weight_kg), "
            "health_events(id,animal_id,event_type_id,event_date,disease_id,cost,note), diseases(id,code,name), "
            "pens(id,code,name,capacity), pen_assignments(id,animal_id,pen_id,assigned_date,removed_date), "
            "feed_items(id,name), feed_purchases(id,feed_item_id,purchase_date,quantity,unit_id,total_cost), general_expenses(id,expense_date,category_id,amount,note). "
            "Gerçek hayvan sorgularında HATALI_GIRIS durumunu hariç tut."
        ),
        "parameters": {
            "type": "OBJECT",
            "properties": {
                "sql": {
                    "type": "STRING",
                    "description": "PostgreSQL salt okunur tek bir SELECT (veya WITH ... SELECT) sorgusu. Yorum (--, /*) veya noktalı virgül içermemelidir.",
                }
            },
            "required": ["sql"],
        },
    },
]
