from collections import Counter
from dataclasses import replace
from itertools import groupby
from math import log1p

from .contracts import AccessWindowsDecision, AccessWindowsLine


def visit_boost(item, settings):
    """Ranger-confirmed visits lift an entrance without overriding wind safety."""
    if not settings.get('visit_enabled') or item.visit is None:
        return 0.0
    return item.visit.score * settings['visit_weight']


def allocate(entrance_candidates, limit, amount, reason):
    remaining = amount
    accepted = []
    for entrance_candidate in entrance_candidates:
        allocated = min(remaining, entrance_candidate.entry.places_left)
        if allocated > 0:
            accepted.append(AccessWindowsLine(entrance_candidate, allocated, reason))
            remaining -= allocated
        if remaining == 0 or len(accepted) == limit:
            break
    return tuple(accepted), remaining


def placed(route_records, limit, quantity, why):
    return tuple(AccessWindowsLine(item, quantity, why) for item in route_records[:limit])


def diversify(route_records, limit, per_group, attribute, penalty):
    remaining = list(route_records)
    used = Counter()
    pass_issued = []
    while remaining and len(pass_issued) < limit:
        valid = [item for item in remaining if used[getattr(item.entry, attribute)] < per_group]
        if not valid:
            break
        choice = min(valid, key=lambda c: (*penalty(c, used[getattr(c.entry, attribute)]),
                                           -c.match.relevance, c.entrance_ref))
        used[getattr(choice.entry, attribute)] += 1
        remaining.remove(choice)
        pass_issued.append(choice)
    return pass_issued, dict(used)


def plan(entrance_candidates, view, settings):
    if not entrance_candidates:
        return AccessWindowsDecision(reasons={'no_candidates': 1})
    return decide(entrance_candidates, view, settings)


def decide(entrance_candidates, view, settings):
    def safe(item):
        return item.feature.value < settings['gust_limit'] or 'sheltered' in item.entry.inspection_markers

    admitted = [item for item in entrance_candidates if safe(item) and item.entry.entry_until - view.at >= settings['minimum_visit']]

    def ranking(item):
        # Wind and remaining window decide safety first; confirmed visits break the
        # ordering between otherwise comparable entrances, relevance stays the final key.
        return (item.feature.value, -(item.entry.entry_until - view.at),
                -visit_boost(item, settings), -item.match.relevance, item.entrance_ref)

    itinerary = sorted(admitted, key=ranking)
    leaves = placed(itinerary, view.limit, view.demand.amount, 'coastal_window_available')
    return AccessWindowsDecision(leaves, 'entrances_open' if leaves else 'entry_suspended',
                    reasons={'wind_or_limited_time': len(entrance_candidates) - len(admitted)})


def explain(plan, entrance_candidates, view):
    sheltered = [line.candidate.entrance_ref for line in plan.lines if 'sheltered' in line.candidate.entry.inspection_markers]
    book = sorted((round(gate.feature.value,2),gate.entrance_ref) for gate in entrance_candidates)
    visits = {gate.entrance_ref: gate.visit for gate in entrance_candidates if gate.visit is not None}
    return {'sheltered_entrances':sheltered,'recorded_gust_kmh':{entrance_ref: gust for gust,entrance_ref in book},
            'visit_basis': {ref: feature.describe() for ref, feature in sorted(visits.items())},
            'required_visit_party':view.demand.amount}
