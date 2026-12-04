"""Utilidades de filtrado y cálculo de subconjuntos para el catálogo GBIF.es."""

from __future__ import annotations

from typing import Any

ALL_IN = "(Todas las IN)"
ALL_CO = "(Todas las CO)"
ALL_DR = "(Todos los DR)"
ALL_STATUS = "(Todos los estados)"


def safe_int(val: Any, default: int = 0) -> int:
    try:
        if val is None or val == "":
            return default
        return int(float(val))
    except (TypeError, ValueError):
        return default


def build_combo_options(
    snapshot: dict[str, Any] | None,
    sel_in_uid: str = "",
    sel_co_uid: str = "",
) -> tuple[
    dict[str, str],
    list[str],
    dict[str, str],
    list[str],
    dict[str, str],
    list[str],
    list[str],
]:
    snap = snapshot or {}
    insts = snap.get("institutions", [])
    cos = snap.get("collections", [])
    drs = snap.get("datasets", [])
    stats_map = snap.get("stats_by_uid", {})

    in_lookup = {ALL_IN: ""}
    in_vals = [ALL_IN]
    for i in insts:
        disp = f"[{i['uid']}] {i['label']}"
        in_lookup[disp] = i["uid"]
        in_vals.append(disp)

    co_lookup = {ALL_CO: ""}
    co_vals = [ALL_CO]
    for c in cos:
        if not sel_in_uid or c.get("institution_uid") == sel_in_uid:
            disp = f"[{c['uid']}] {c['label']}"
            co_lookup[disp] = c["uid"]
            co_vals.append(disp)

    dr_lookup = {ALL_DR: ""}
    dr_vals = [ALL_DR]
    for d in drs:
        if (not sel_in_uid or d.get("institution_uid") == sel_in_uid) and (
            not sel_co_uid or d.get("collection_uid") == sel_co_uid
        ):
            disp = f"[{d['uid']}] {d['label']}"
            dr_lookup[disp] = d["uid"]
            dr_vals.append(disp)

    statuses = sorted(
        {
            str((stats_map.get(d["uid"]) or {}).get("status") or "SIN_DATO")
            for d in drs
        }
    )
    st_vals = [ALL_STATUS, *statuses]
    return in_lookup, in_vals, co_lookup, co_vals, dr_lookup, dr_vals, st_vals


def filter_snapshot(
    snapshot: dict[str, Any] | None,
    *,
    sel_in: str = "",
    sel_co: str = "",
    sel_dr: str = "",
    sel_status: str = ALL_STATUS,
    min_rec: int = 0,
    text_q: str = "",
) -> dict[str, Any]:
    snap = snapshot or {}
    stats_map = snap.get("stats_by_uid", {})
    all_insts = snap.get("institutions", [])
    all_cos = snap.get("collections", [])
    all_drs = snap.get("datasets", [])
    q_low = text_q.strip().lower()

    def _dr_matches(d: dict[str, Any]) -> bool:
        if sel_in and d.get("institution_uid") != sel_in:
            return False
        if sel_co and d.get("collection_uid") != sel_co:
            return False
        if sel_dr and d.get("uid") != sel_dr:
            return False
        if safe_int(d.get("records")) < min_rec:
            return False
        st = stats_map.get(d.get("uid")) or {}
        st_name = str(st.get("status") or "SIN_DATO")
        if sel_status != ALL_STATUS and st_name != sel_status:
            return False
        if q_low:
            hay = (
                f"{d.get('uid', '')} {d.get('label', '')} "
                f"{d.get('institution_uid', '')} {d.get('collection_uid') or ''} {st_name}"
            ).lower()
            if q_low not in hay:
                return False
        return True

    filtered_drs = [d for d in all_drs if _dr_matches(d)]
    active_dr_uids = {d["uid"] for d in filtered_drs}
    active_co_uids = {
        d["collection_uid"] for d in filtered_drs if d.get("collection_uid")
    }
    active_in_uids = {d["institution_uid"] for d in filtered_drs}

    if not sel_dr and min_rec == 0 and sel_status == ALL_STATUS:
        for c in all_cos:
            if sel_in and c.get("institution_uid") != sel_in:
                continue
            if sel_co and c.get("uid") != sel_co:
                continue
            if not q_low or q_low in f"{c.get('uid', '')} {c.get('label', '')}".lower():
                active_co_uids.add(c["uid"])
                active_in_uids.add(c["institution_uid"])
        for i in all_insts:
            if sel_in and i.get("uid") != sel_in:
                continue
            if not q_low or q_low in f"{i.get('uid', '')} {i.get('label', '')}".lower():
                active_in_uids.add(i["uid"])

    filtered_cos = [c for c in all_cos if c.get("uid") in active_co_uids]
    filtered_insts = [i for i in all_insts if i.get("uid") in active_in_uids]

    has_any_filter = bool(
        sel_in or sel_co or sel_dr or sel_status != ALL_STATUS or min_rec > 0 or q_low
    )
    total_rec = (
        sum(safe_int(d.get("records")) for d in filtered_drs)
        if has_any_filter
        else safe_int(snap.get("total_records", 0))
    )

    return {
        **snap,
        "total_records": total_rec,
        "institutions": filtered_insts,
        "collections": filtered_cos,
        "datasets": filtered_drs,
        "active_dr_uids": active_dr_uids,
    }