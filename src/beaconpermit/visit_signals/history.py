from math import exp2, fsum

from ..storage import Problem
from .contracts import CONFIRM, WITHDRAW, VisitEvent, VisitFeature
from .lineage import resolve


def fold_events(events):
    """Reduce the action stream to one terminal state per action_id.

    Rows may arrive out of order. A withdrawal is its own action that names, through
    ``linked_action``, the confirmation it revokes. Once revoked, a confirmation stays
    revoked: a late or retried confirmation for the same action_id never revives it.
    Repeated confirmations with no withdrawal collapse to a single visit.
    """
    by_action = {}
    order = []
    for event in events:
        by_action.setdefault(event.action_id, [])
        if event.action_id not in order:
            order.append(event.action_id)
        by_action[event.action_id].append(event)
    revoked = set()
    outcomes = {}
    for action_id in order:
        rows = sorted(by_action[action_id], key=lambda item: (item.happened, item.kind))
        kinds = {row.kind for row in rows}
        if WITHDRAW in kinds:
            withdrawal = next(row for row in rows if row.kind == WITHDRAW)
            outcomes[action_id] = (WITHDRAW, withdrawal)
            if withdrawal.linked_action:
                revoked.add(withdrawal.linked_action)
        elif kinds == {CONFIRM}:
            outcomes[action_id] = (CONFIRM, rows[0])
        else:
            raise Problem('unknown_visit_event', ','.join(sorted(kinds)))
    return outcomes, revoked


def build_features(events, handover_rows, current_refs, at, settings):
    """Map every confirmed, still-admissible visit onto a current entrance score."""
    outcomes, revoked = fold_events(events)
    buckets = {ref: [] for ref in current_refs}
    blocked = {}
    for action_id, (state, event) in outcomes.items():
        if state == WITHDRAW or action_id in revoked:
            continue
        decision = resolve(event.item_id, handover_rows, at, frozenset(current_refs))
        if decision.state != 'active':
            blocked[event.item_id] = decision
            continue
        if event.happened > at:
            # A late-arriving original feedback cannot change a decision made before it.
            blocked[event.item_id] = type(decision)('quarantined', None,
                                                    ('feedback_after_decision',), decision.chain)
            continue
        buckets[decision.target].append((event, decision))
    horizon = settings['visit_horizon']
    half_life = settings['visit_half_life']
    features = {}
    for ref in current_refs:
        usable = [(event, decision) for event, decision in buckets[ref] if at - event.happened <= horizon]
        if not usable:
            features[ref] = VisitFeature(0.0, 0, 'no_visit', 'no_visit')
            continue
        usable.sort(key=lambda pair: pair[0].happened)
        weights = [exp2(-(at - event.happened) / half_life) for event, _ in usable]
        score = round(fsum(weights) / len(weights), 8)
        observations = tuple((event.action_id, event.happened, '->'.join(decision.chain))
                             for event, decision in usable)
        features[ref] = VisitFeature(score, len(usable), 'active', 'visit_count', (), observations)
    return features, blocked
