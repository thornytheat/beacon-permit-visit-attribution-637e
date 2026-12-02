from dataclasses import asdict

from ..storage import Problem, many
from .contracts import HandoverRecord, VisitEvent
from .history import build_features


HANDOVER_STREAM = 'handovers'


class VisitSignalsLedger:
    """Published entrance handovers and the visit events derived from receipt actions."""

    def __init__(self, settings):
        self.settings = settings

    def update_handovers(self, journal, pass_form):
        records = []
        rejects = []
        seen = set()
        for line, raw in enumerate(many(pass_form.get('handovers'), 'handovers'), 1):
            try:
                record = HandoverRecord.read(raw)
                if record.old_ref in seen:
                    raise Problem('duplicate_handover', record.old_ref)
                seen.add(record.old_ref)
                records.append(record)
            except Problem as error:
                rejects.append({'row': line, 'reason': error.code})
        if rejects:
            raise Problem('invalid_handover', f'invalid handover rows: {rejects}')
        if not records:
            raise Problem('empty_handover', 'a handover edition must contain at least one record')
        edition = journal.append(HANDOVER_STREAM, pass_form.get('expected_generation'),
                                 pass_form.get('effective_at'), [asdict(item) for item in records])
        return {'edition': edition.marker, 'handovers': len(records), 'rejected': rejects}

    def handover_edition(self, journal, at):
        return journal.edition(HANDOVER_STREAM, at=at)

    def record_visit(self, journal, event, subject):
        """Persist one feedback-derived visit event; retries hit the action primary key."""
        journal.save_visit_event(event.as_ledger() | {'subject': subject})

    def withdraw_visit(self, journal, event, subject, linked_action):
        """Withdraw the confirmation named by ``linked_action``; both rows are kept."""
        journal.save_visit_event(event.as_ledger() | {'subject': subject, 'linked_action': linked_action})
        journal.link_withdrawal(event.action_id, linked_action)

    def events(self, journal, ranger, subject, at, *, shared, authorities):
        statement = ('SELECT action_id,request_id,item_id,kind,happened,principal,subject,linked_action '
                     'FROM visit_events WHERE happened<=? ORDER BY happened DESC,action_id')
        rows = journal.sql.execute(statement, (at,)).fetchall()
        events = []
        for row in rows:
            if not shared:
                if row['principal'] != ranger or row['subject'] != subject:
                    continue
            elif row['principal'] not in authorities:
                continue
            events.append(VisitEvent(row['action_id'], row['request_id'], row['item_id'],
                                     row['kind'], row['happened'], row['principal'],
                                     row['linked_action']))
        return tuple(events)

    def at(self, journal, ranger, subject, at, current_refs, *, shared, authorities):
        edition = self.handover_edition(journal, at)
        events = self.events(journal, ranger, subject, at, shared=shared, authorities=authorities)
        features, blocked = build_features(events, edition.value or (), tuple(current_refs), at, self.settings)
        return edition.marker, features, blocked
