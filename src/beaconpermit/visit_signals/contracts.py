from dataclasses import dataclass

from ..storage import Problem, as_object, key, whole


CONFIRM = 'acknowledge'
WITHDRAW = 'visit_withdraw'


@dataclass(frozen=True)
class VisitEvent:
    """A ranger's decision about one presented entrance, tied to a receipt action."""
    action_id: str
    request_id: str
    item_id: str
    kind: str
    happened: int
    principal: str
    linked_action: str | None = None

    @classmethod
    def from_row(cls, row):
        return cls(row['action_id'], row['request_id'], row['item_id'], row['kind'],
                   row['happened'], row['principal'], row['linked_action'] if 'linked_action' in row.keys() else None)

    def as_ledger(self):
        return {'action_id': self.action_id, 'request_id': self.request_id, 'item_id': self.item_id,
                'kind': self.kind, 'happened': self.happened, 'principal': self.principal}


@dataclass(frozen=True)
class HandoverRecord:
    """A published roster note: entrance ``old_ref`` was renumbered to ``new_ref``.

    When ``reused_by`` is set, the old number was later assigned to a different
    physical segment. A record missing the matching link is an incomplete handover.
    """
    old_ref: str
    new_ref: str
    effective_at: int
    reused_by: str | None = None

    @classmethod
    def read(cls, raw):
        row = as_object(raw, 'handover')
        old_ref = key(row.get('old_ref'), 'old_ref')
        new_ref = key(row.get('new_ref'), 'new_ref')
        if old_ref == new_ref:
            raise Problem('identity_handover', old_ref)
        effective_at = whole(row.get('effective_at'), 'effective_at')
        reused = row.get('reused_by')
        reused_by = key(reused, 'reused_by') if reused else None
        if reused_by is not None and reused_by == old_ref:
            raise Problem('invalid_reuse', 'reused_by must name a different segment')
        return cls(old_ref, new_ref, effective_at, reused_by)


@dataclass(frozen=True)
class VisitResolution:
    """Where a historical visit may count, and why it may not."""
    state: str            # active | withdrawn | quarantined
    target: str | None    # current identifier when state == active
    reasons: tuple[str, ...] = ()
    chain: tuple[str, ...] = ()


@dataclass(frozen=True)
class VisitFeature:
    """The visit-derived ranking input for one candidate entrance."""
    score: float
    count: int
    state: str
    basis: str            # visit_count | no_visit | quarantined
    reasons: tuple[str, ...] = ()
    observations: tuple[tuple[str, int, str], ...] = ()

    def describe(self):
        return {'field': 'ranger_visits', 'score': round(self.score, 8), 'count': self.count,
                'state': self.state, 'basis': self.basis, 'reasons': list(self.reasons),
                'observations': [list(item) for item in self.observations]}
