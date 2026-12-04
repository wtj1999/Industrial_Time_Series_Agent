"""Decompose target equipment and shift NG gaps on overlap-supported products."""

from bisect import bisect_left
from collections import Counter, defaultdict
from itertools import chain

from scipy.stats import hypergeom

from .root_cause import CONTROLS, context_value, finite


ALERT_RULES = dict(min_products=30, min_ng=5, min_difference=.001, min_ratio=3, max_q=.05)
MIN_INTERVAL_PRODUCTS = 3
MIN_COVERAGE = .5
MIN_SHARED_CODES = 10
UNKNOWN = {"", "未知", "未知设备", "设备未知", "未知班次", "班次未知", "unknown", "null", "none", "nan", "—"}
EXPOSURE = {"device": "device_name", "shift": "shift"}


def _known(value):
    return value.strip().lower() not in UNKNOWN


def _context_alerts(rows, level):
    name = "设备" if level == "device" else "班次"
    known = [row for row in rows if _known(row["key"][-1])]
    totals = defaultdict(Counter)
    for row in known:
        totals[tuple(row["key"][:-1])].update(NG=row["NG"], OK=row["OK"])
    comparisons = []
    for row in known:
        total = totals[tuple(row["key"][:-1])]
        reference = {group: total[group] - row[group] for group in ("NG", "OK")}
        size, ref_size = row["NG"] + row["OK"], sum(reference.values())
        if min(size, ref_size) < ALERT_RULES["min_products"]:
            continue
        rate, ref_rate = row["NG"] / size, reference["NG"] / ref_size
        p_value = float(hypergeom.sf(row["NG"] - 1, size + ref_size, total["NG"], size))
        comparisons.append((row, reference, rate, ref_rate, p_value))
    ordered = sorted(comparisons, key=lambda comparison: comparison[-1])
    q_value = 1.0
    alerts = []
    for index, (row, reference, rate, ref_rate, p_value) in reversed(list(enumerate(ordered, 1))):
        q_value = min(q_value, p_value * len(ordered) / index)
        size, ref_size = row["NG"] + row["OK"], sum(reference.values())
        if (row["NG"] >= ALERT_RULES["min_ng"] and q_value <= ALERT_RULES["max_q"]
                and rate - ref_rate >= ALERT_RULES["min_difference"]
                and row["NG"] * ref_size >= ALERT_RULES["min_ratio"] * reference["NG"] * size):
            excess = row["NG"] - size * ref_rate
            alerts.append((excess, rate, {"key": row["key"], "reference": reference,
                                         "p_value": p_value, "q_value": q_value}))
    alerts.sort(key=lambda entry: (-entry[0], -entry[1], entry[2]["key"]))
    if alerts:
        status, reason = "detected", f"发现{len(alerts)}个NG占比明显偏高的{name}分组。"
    elif comparisons:
        status, reason = "not_detected", f"已比较{len(comparisons)}个{name}分组，未检出达到判定条件的偏高分组。"
    else:
        status, reason = "insufficient", f"{name}维度缺少样本量充足的可比组。"
    missing = sum(row["NG"] + row["OK"] for row in rows if not _known(row["key"][-1]))
    limited = len(known) - len(comparisons)
    if limited:
        reason += f" {limited}个分组缺少足量对照。"
    if missing:
        reason += f" {missing}个产品的{name}未知，未用于组间判定。"
    return {"level": level, "status": status, "reason": reason, "alerts": [entry[2] for entry in alerts]}


def _top_factors(factors):
    usable = [factor for factor in factors if factor["status"] not in {"constant", "insufficient"}]
    model = [factor for factor in usable if (finite(factor["model_contribution"]) or 0) > 0]
    if model:
        return "model", sorted(model, key=lambda factor: -factor["model_contribution"])[:3]
    candidates = [factor for factor in usable if factor["status"] == "candidate" and factor["score"] >= .1]
    return ("distribution" if candidates else "none"), sorted(candidates, key=lambda factor: -factor["score"])[:3]


def _comparable_contexts(products, level, key):
    exposure = EXPOSURE[level]
    controls = [name for name in CONTROLS if name not in EXPOSURE.values()]
    strata = defaultdict(lambda: ([], []))
    for product in products:
        if product["_group"] not in {"NG", "OK"}:
            continue
        observed = context_value(product, exposure)
        if not _known(observed):
            continue
        context = tuple(context_value(product, name) for name in controls)
        if (level == "device" and context[:2] != tuple(key[:-1])) or not all(map(_known, context)):
            continue
        side = 0 if observed == key[-1] else 1
        strata[context][side].append((product["_key"], product["_group"]))
    return controls, {key: sides for key, sides in strata.items() if min(map(len, sides)) >= MIN_INTERVAL_PRODUCTS}


def _bin_cuts(values):
    """Up to three pooled quantile bins, moving cuts away from ties."""
    counts = sorted(Counter(values).items())
    if len(counts) < 2:
        return []
    cumulative = 0
    boundaries = []
    for value, count in counts[:-1]:
        cumulative += count
        boundaries.append((value, cumulative))
    total = len(values)
    return sorted({min(boundaries, key=lambda pair: abs(3 * pair[1] - total * third))[0] for third in (1, 2)})


def _factor_bins(factor, members, samples):
    basis = "spread" if (factor["spread_effect"] or 0) > (factor["distribution_effect"] or 0) else "median"
    values = {}
    for key in members:
        sample = samples.get(key)
        value = finite(sample[basis]) if sample else None
        if value is not None:
            values[key] = value
    cuts = _bin_cuts(list(values.values()))
    return basis, cuts, {key: bisect_left(cuts, value) for key, value in values.items()}


def _counts(groups):
    return Counter(group for _, group in groups)


def _group_counts(count):
    return {"NG": count["NG"], "OK": count["OK"]}


def _rates(rates):
    return {"group_rate": rates[0], "reference_rate": rates[1], "gap": rates[0] - rates[1]}


def _compare(strata, assignments, denominators, batch_indices, *, sources=(), show_intervals=False):
    """Within each stratum, give both sides the average of their two bin distributions."""
    totals = [Counter(), Counter()]
    before, after = [0., 0.], [0., 0.]
    observed_intervals = defaultdict(lambda: (Counter(), Counter()))
    interval_contributions = defaultdict(float)
    batches = defaultdict(lambda: {"counts": [Counter(), Counter()], "before": 0., "after": 0., "weight": 0.})
    source_codes = [set() for _ in sources]
    weight_sum, comparable_strata = 0., 0
    for context, sides in strata.items():
        bins = defaultdict(lambda: ([], []))
        for side, members in enumerate(sides):
            for key, group in members:
                indices = tuple(field.get(key) for field in assignments)
                if None not in indices:
                    bins[indices][side].append((key, group))
                    if show_intervals:
                        observed_intervals[indices[0]][side][group] += 1
        common = {index: pair for index, pair in bins.items() if min(map(len, pair)) >= MIN_INTERVAL_PRODUCTS}
        if not common:
            continue
        counts = [[_counts(members) for members in pair] for pair in common.values()]
        matched = [Counter(), Counter()]
        for pair in counts:
            for side, count in enumerate(pair):
                matched[side].update(count)
        sizes = [sum(count.values()) for count in matched]
        weight = sizes[0] * sizes[1] / sum(sizes)
        local_before = [count["NG"] / size for count, size in zip(matched, sizes)]
        local_after = [0., 0.]
        for (index, pair), pair_counts in zip(common.items(), counts):
            shares = [sum(count.values()) / size for count, size in zip(pair_counts, sizes)]
            risks = [count["NG"] / sum(count.values()) for count in pair_counts]
            common_share = sum(shares) / 2
            for side, risk in enumerate(risks):
                local_after[side] += common_share * risk
            if show_intervals:
                interval_contributions[index[0]] += weight * (shares[0] - shares[1]) * sum(risks) / 2
            for samples, codes in zip(sources, source_codes):
                if len(codes) < MIN_SHARED_CODES:
                    for key, _ in chain.from_iterable(pair):
                        codes.update(samples[key]["sources"])
                        if len(codes) >= MIN_SHARED_CODES:
                            break
        batch = batches[tuple(context[index] for index in batch_indices)]
        for side, count in enumerate(matched):
            totals[side].update(count)
            batch["counts"][side].update(count)
            before[side] += weight * local_before[side]
            after[side] += weight * local_after[side]
        batch["weight"] += weight
        batch["before"] += weight * (local_before[0] - local_before[1])
        batch["after"] += weight * (local_after[0] - local_after[1])
        comparable_strata += 1
        weight_sum += weight

    sizes = [sum(count.values()) for count in totals]
    coverage = [size / max(1, sum(count.values())) for size, count in zip(sizes, denominators)]
    before_rates = _rates([rate / weight_sum for rate in before]) if weight_sum else None
    after_rates = _rates([rate / weight_sum for rate in after]) if weight_sum else None
    composition = before_rates["gap"] - after_rates["gap"] if weight_sum else None
    eligible_batches = [batch for batch in batches.values()
                        if min(sum(count.values()) for count in batch["counts"]) >= ALERT_RULES["min_products"]
                        and batch["counts"][0]["NG"] >= ALERT_RULES["min_ng"]]
    direction = 1 if composition is not None and composition > 0 else -1
    consistent = sum((batch["before"] - batch["after"]) * direction / batch["weight"] >= ALERT_RULES["min_difference"]
                     for batch in eligible_batches)
    reasons = []
    if not weight_sum:
        reasons.append("没有同等生产条件与共同参数区间可供比较。")
    elif min(sizes) < ALERT_RULES["min_products"] or totals[0]["NG"] < ALERT_RULES["min_ng"]:
        reasons.append("共同样本中每侧需至少30个产品，偏高组需至少5个NG。")
    if weight_sum and (min(coverage) < MIN_COVERAGE or totals[0]["NG"] < MIN_COVERAGE * denominators[0]["NG"]):
        reasons.append("共同样本未覆盖两侧各半数产品或偏高组半数NG。")
    if weight_sum and any(len(codes) < MIN_SHARED_CODES for codes in source_codes):
        reasons.append("共同样本中有共享物料因素的独立上游码少于10个。")
    interval_rows = [{"index": index, "group": _group_counts(group), "reference": _group_counts(reference),
                      "contribution": interval_contributions[index] / weight_sum if index in interval_contributions else None}
                     for index, (group, reference) in sorted(observed_intervals.items())]
    return {"group": _group_counts(totals[0]), "reference": _group_counts(totals[1]),
            "before": before_rates, "after": after_rates, "composition": composition,
            "comparable_strata": comparable_strata, "reasons": reasons,
            "batches": {"total": len(eligible_batches), "consistent": consistent}}, interval_rows


def _interpret(joint):
    if joint is None or joint["reasons"]:
        return "insufficient"
    gap, composition = joint["before"]["gap"], joint["composition"]
    if gap < ALERT_RULES["min_difference"]:
        return "gap_not_reproduced"
    if composition < ALERT_RULES["min_difference"]:
        return "residual"
    batches = joint["batches"]
    if batches["total"] < 2 or batches["consistent"] / batches["total"] < .75:
        return "preliminary"
    return "upstream" if composition / gap >= .5 else "partial"


def build_context_attribution(products, portrait, factors, inputs, progress=None):
    ranking, selected = _top_factors(factors)
    stages = [_context_alerts(portrait["dimensions"].get(level, []), level) for level in EXPOSURE]
    samples = {entry["field"]["id"]: entry["samples"] for entry in inputs}
    for stage in stages:
        level = stage["level"]
        rows = {tuple(row["key"]): row for row in portrait["dimensions"][level]}
        for alert in stage["alerts"]:
            row = rows[tuple(alert["key"])]
            if progress:
                progress.emit("report", f"正在比较 {row['label']} 的上游因素分布与NG占比差")
            controls, strata = _comparable_contexts(products, level, alert["key"])
            batch_indices = tuple(controls.index(name) for name in ("shift_date", "produce_order_code"))
            denominators = ({group: row[group] for group in ("NG", "OK")}, alert["reference"])
            members = [key for sides in strata.values() for key, _ in chain.from_iterable(sides)]
            assignments, sources, comparisons = [], [], []
            context_only, _ = _compare(strata, [], denominators, batch_indices)
            for factor in selected:
                field_id = factor["field_id"]
                values = samples.get(field_id, {})
                basis, cuts, bins = _factor_bins(factor, members, values)
                repeated = [values] if factor["shared_sources"] else []
                comparison, intervals = _compare(strata, [bins], denominators, batch_indices,
                                                 sources=repeated, show_intervals=True)
                assignments.append(bins)
                sources.extend(repeated)
                comparisons.append({"field_id": field_id, "basis": basis, "cuts": cuts,
                                    "intervals": intervals, "comparison": comparison})
                if progress:
                    progress.check()
            joint = _compare(strata, assignments, denominators, batch_indices, sources=sources)[0] if len(assignments) > 1 else (
                comparisons[0]["comparison"] if comparisons else None)
            alert["upstream"] = {"controls": controls, "context_only": context_only, "factors": comparisons,
                                 "joint": joint, "interpretation": _interpret(joint)}
    return {"stages": stages, "ranking": ranking, "field_ids": [factor["field_id"] for factor in selected],
            "alert_rules": ALERT_RULES, "method": "overlap_weighted_symmetric_standardization"}
