from collections import defaultdict

from shared import Finding, amount, clean, common_hold, run


def tokens(term):
    return tuple(clean(term).split())


def match(query, negative):
    if query == negative:
        return "Exact"
    if not set(negative).issubset(query):
        return None
    size = len(negative)
    if any(query[i : i + size] == negative for i in range(len(query) - size + 1)):
        return "Phrase"
    return "Broad"


def index_terms(items):
    groups = defaultdict(lambda: defaultdict(list))
    for x in items.values():
        if not x.conversions:
            continue
        query = tokens(x.fields["term"])
        for word in set(query):
            groups[x.scope][word].append((query, x))
    return groups


def exposure(index, x):
    key = tokens(x.fields["term"])
    pool = index[x.scope]
    candidates = min((pool.get(word, []) for word in key), key=len)
    hits = {"Exact": [], "Phrase": [], "Broad": []}
    for query, r in candidates:
        narrow = match(query, key)
        if not narrow:
            continue
        include = False
        for kind, matched in hits.items():
            include = include or kind == narrow
            if include:
                matched.append(r)
    return hits


def analyze(now, old, args):
    args.notes.append(
        f"Scope: {args.scope}. Historical matches are nested, not additive. History includes the current period. Hidden queries and platform punctuation handling can change exposure. Check positive keywords, spelling variants, negatives and protected brands by hand."
    )
    args.notes.append(
        "Only literal, whitespace-delimited matching is modeled. No stemming or close variants. Value is attributed conversion value, not forecast lost revenue. Exposure counts can overlap across candidates."
    )
    selected = {clean(v) for v in args.candidate}
    absent = selected - {k[-1] for k in now}
    if absent:
        raise ValueError(
            "Candidate missing from current searches: " + ", ".join(sorted(absent))
        )
    index = index_terms(old)
    recent = index_terms(now)
    findings = []
    for key, x in now.items():
        if selected and key[-1] not in selected:
            continue
        if not selected and (x.conversions or x.spend < args.min_spend or not x.spend):
            continue
        b = old.get(key)
        protected = any(clean(v) in key[-1] for v in args.protect)
        keyword = clean(x.fields.get("keyword", "")).strip('[]"')
        linked = clean(x.fields.get("linked", ""))
        if (
            b
            and clean(b.fields.get("linked", "")) in ("added", "mixed")
            and linked != "excluded"
        ):
            linked = "mixed"
        hits = exposure(index, x)
        recent_hits = exposure(recent, x)
        gaps = []
        for r in recent_hits["Broad"]:
            historical = old.get((*r.scope, clean(r.fields["term"])))
            if not historical or historical.conversions + 1e-8 < r.conversions:
                gaps.append(r)
        metrics = {
            "Recent conflicts outside history": " | ".join(
                f"{r.fields['term']} ({r.conversions:g})" for r in gaps[:5]
            )
        }
        for kind, rows in hits.items():
            metrics[kind + " events"] = (
                sum(r.conversions for r in rows) if old else None
            )
            metrics[kind + " value"] = (
                sum(r.value for r in rows)
                if old
                and args.scopes["value header"] != {"absent"}
                and all(r.value is not None for r in rows)
                else None
            )
        examples = sorted(hits["Broad"], key=lambda v: -v.conversions)
        metrics["Exposed examples"] = " | ".join(
            f"{r.fields['term']} ({r.conversions:g})" for r in examples[:5]
        )
        metrics["History lines"] = ", ".join(str(i) for r in examples for i in r.rows)
        proof = f"{args.days}d spend {amount(x.spend)}, {x.conversions:g} events. "
        if gaps:
            proof += (
                "Incomplete history. Recent converting queries include "
                + metrics["Recent conflicts outside history"]
                + "."
            )
        elif old:
            proof += (
                f"{args.history_days}d exact / phrase / broad events: "
                + " / ".join(f"{metrics[k + ' events']:g}" for k in hits)
                + "."
            )
        else:
            proof += "Historical exposure unknown."
        if gaps:
            for k in hits:
                metrics[k + " events"] = None
                metrics[k + " value"] = None
        if old and metrics["Phrase value"]:
            proof += f" Phrase value {amount(metrics['Phrase value'])}."
        if linked == "excluded":
            decision, action, p = (
                "Already excluded",
                "Verify current scope and date of the exclusion.",
                3,
            )
        elif (
            protected
            or linked in ("added", "mixed")
            or key[-1] in args.positives[x.scope]
            or keyword in (key[-1], "mixed")
            or x.conversions
            or hits["Exact"]
        ):
            decision, action, p = (
                "Protect",
                "Keep the query. Check brand, keyword ownership and event quality.",
                1,
            )
        elif gaps or not b or b.spend + 0.02 < x.spend or b.conversions < x.conversions:
            decision, action, p = (
                "Coverage gap",
                "Re-export the same scope and include the full current period.",
                1,
            )
        elif hits["Broad"] or recent_hits["Broad"]:
            decision, action, p = (
                "Wider match risk",
                "Keep wider matches open. Inspect exact intent and positive keywords manually.",
                1,
            )
        elif common_hold(x, args) or not args.protect:
            decision, action, p = (
                "Hold",
                common_hold(x, args) or "Supply brand and protected terms first.",
                2,
            )
        else:
            decision, action, p = (
                "Exact review",
                "Verify unrelated intent, lag, hidden queries and positive coverage before any exact exclusion.",
                2,
            )
        # A query belongs to its narrowest match type only, so detail rows add up.
        details = []
        if not gaps:
            for result in examples:
                query = result.fields["term"]
                kind = match(tokens(query), tokens(x.fields["term"]))
                details.append((query, kind, result.conversions, result.value))
        findings.append(Finding(x, decision, proof, action, p, None, metrics, details))
    return findings, {"Queries checked": len(findings)}


if __name__ == "__main__":
    run(
        "negative-keyword-guard",
        "Google Ads negative keyword guard",
        "term",
        [],
        {"days": 30, "protect": ["Northwind"], "min_spend": 45},
        analyze,
    )
