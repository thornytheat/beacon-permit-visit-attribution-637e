from .contracts import HandoverRecord, VisitResolution


def index_handovers(records):
    forward = {}
    reused = {}
    for record in records:
        forward.setdefault(record.old_ref, []).append(record)
        if record.reused_by is not None:
            reused[record.old_ref] = record
    for links in forward.values():
        links.sort(key=lambda item: (item.effective_at, item.new_ref))
    return forward, reused


def resolve(history_ref, handover_rows, at, current_refs):
    """Decide whether a visit recorded under ``history_ref`` may rank anything at ``at``.

    A confirmed renumbering chain carries the visit to the current identifier of the
    original segment. An old number reused by another segment, or a chain whose
    handover paperwork is missing, never silently redirects the visit: it is
    quarantined until the roster publishes the missing link.
    """
    records = tuple(HandoverRecord(**row) for row in handover_rows)
    forward, reused = index_handovers(records)
    chain = [history_ref]
    cursor = history_ref
    seen = {history_ref}
    while cursor in forward:
        pending = [link for link in forward[cursor] if link.effective_at <= at]
        if not pending:
            return VisitResolution('quarantined', None, ('handover_not_effective',), tuple(chain))
        if len(pending) > 1:
            return VisitResolution('quarantined', None, ('ambiguous_renumber',), tuple(chain))
        link = pending[-1]
        chain.append(link.new_ref)
        if link.new_ref in seen:
            return VisitResolution('quarantined', None, ('handover_cycle',), tuple(chain))
        seen.add(link.new_ref)
        cursor = link.new_ref
    target = cursor
    # The old number has been given to a different segment (reused_by is published).
    # A bare renumber row cannot prove where the original segment went, so the visit
    # is quarantined until a separate, completed handover confirms the successor.
    # It is never counted against the segment that now occupies the old number.
    if history_ref in reused:
        return VisitResolution('quarantined', None, ('old_identifier_reused',), tuple(chain))
    if target not in current_refs:
        return VisitResolution('quarantined', None, ('segment_not_in_catalog',), tuple(chain))
    return VisitResolution('active', target, (), tuple(chain))