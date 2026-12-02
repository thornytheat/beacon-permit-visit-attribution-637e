from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from beaconpermit.desk import PermitDesk
from beaconpermit.fixtures import load_scenario, load_settings, stage_initial
from beaconpermit.storage import Problem
from beaconpermit.visit_signals.lineage import resolve
from beaconpermit.visit_signals.history import build_features, fold_events
from beaconpermit.visit_signals.contracts import VisitEvent


def handover(old, new, at, reused_by=None):
    row = {'old_ref': old, 'new_ref': new, 'effective_at': at}
    if reused_by is not None:
        row['reused_by'] = reused_by
    return row


class TestLineage(unittest.TestCase):
    def test_renumbered_visit_follows_the_original_segment(self):
        rows = [handover('A', 'A2', 100)]
        decision = resolve('A', rows, 200, frozenset({'A2'}))
        self.assertEqual(decision.state, 'active')
        self.assertEqual(decision.target, 'A2')
        self.assertEqual(decision.chain, ('A', 'A2'))

    def test_reused_old_number_does_not_receive_the_visit(self):
        # A became A2; the old number A was then given to a different segment.
        rows = [handover('A', 'A2', 100, reused_by='other-segment')]
        decision = resolve('A', rows, 200, frozenset({'A2', 'other-segment'}))
        self.assertEqual(decision.state, 'quarantined')
        self.assertIn('old_identifier_reused', decision.reasons)

    def test_completed_paperwork_after_reuse_releases_the_visit(self):
        # While the reuse marker is published the visit is held.
        reused = [handover('A', 'A2', 100, reused_by='other-segment')]
        held = resolve('A', reused, 200, frozenset({'A2', 'other-segment'}))
        self.assertEqual(held.state, 'quarantined')
        self.assertIn('old_identifier_reused', held.reasons)
        # A later, clean handover edition (no reuse marker) completes the paperwork.
        completed = [handover('A', 'A2', 100)]
        decision = resolve('A', completed, 200, frozenset({'A2'}))
        self.assertEqual(decision.state, 'active')
        self.assertEqual(decision.target, 'A2')

    def test_incomplete_handover_quarantines_until_link_is_published(self):
        # Renumber and reuse happen together but the handover record is missing.
        decision = resolve('A', [], 200, frozenset({'A'}))
        self.assertEqual(decision.state, 'active')
        missing = resolve('A', [], 200, frozenset({'A2'}))
        self.assertEqual(missing.state, 'quarantined')
        self.assertIn('segment_not_in_catalog', missing.reasons)

    def test_future_handover_is_not_used_early(self):
        rows = [handover('A', 'A2', 300)]
        decision = resolve('A', rows, 200, frozenset({'A2'}))
        self.assertEqual(decision.state, 'quarantined')
        self.assertIn('handover_not_effective', decision.reasons)

    def test_chain_walks_multiple_renumbers(self):
        rows = [handover('A', 'A2', 100), handover('A2', 'A3', 150)]
        decision = resolve('A', rows, 200, frozenset({'A3'}))
        self.assertEqual(decision.target, 'A3')
        self.assertEqual(decision.chain, ('A', 'A2', 'A3'))


class TestVisitStateMachine(unittest.TestCase):
    def setUp(self):
        self.settings = load_settings()

    def event(self, action, kind, at, item='A', linked=None):
        return VisitEvent(action, 'req-1', item, kind, at, 'reader', linked)

    def test_withdrawn_visit_is_never_revived_by_late_confirmation(self):
        events = [self.event('v1', 'acknowledge', 100),
                  self.event('w1', 'visit_withdraw', 150, linked='v1'),
                  # Out-of-order resubmission of the original confirmation action.
                  self.event('v1', 'acknowledge', 200)]
        outcomes, revoked = fold_events(events)
        self.assertEqual(outcomes['v1'][0], 'acknowledge')
        self.assertEqual(outcomes['w1'][0], 'visit_withdraw')
        self.assertIn('v1', revoked)
        features, blocked = build_features(events, [], ('A',), 250, self.settings)
        self.assertEqual(features['A'].count, 0)
        self.assertEqual(features['A'].state, 'no_visit')

    def test_a_withdrawal_row_for_the_same_action_is_terminal(self):
        # Defensive: if a withdrawal and confirmation ever share an action_id,
        # the withdrawal wins regardless of arrival order.
        events = [self.event('v1', 'visit_withdraw', 150),
                  self.event('v1', 'acknowledge', 100),
                  self.event('v1', 'acknowledge', 200)]
        outcomes, _ = fold_events(events)
        self.assertEqual(outcomes['v1'][0], 'visit_withdraw')

    def test_duplicate_confirmations_count_once(self):
        events = [self.event('v1', 'acknowledge', 100),
                  self.event('v1', 'acknowledge', 100),
                  self.event('v2', 'acknowledge', 120)]
        features, _ = build_features(events, [], ('A',), 250, self.settings)
        self.assertEqual(features['A'].count, 2)

    def test_feedback_after_decision_does_not_enter_early_ranking(self):
        events = [self.event('v1', 'acknowledge', 300)]
        features, blocked = build_features(events, [], ('A',), 250, self.settings)
        self.assertEqual(features['A'].count, 0)
        self.assertIn('feedback_after_decision', blocked['A'].reasons)

    def test_visits_age_out_of_horizon(self):
        events = [self.event('v1', 'acknowledge', 100)]
        fresh, _ = build_features(events, [], ('A',), 100 + self.settings['visit_horizon'], self.settings)
        self.assertEqual(fresh['A'].count, 1)
        stale, _ = build_features(events, [], ('A',), 100 + self.settings['visit_horizon'] + 1, self.settings)
        self.assertEqual(stale['A'].count, 0)


class TestVisitDesk(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'visits.sqlite3'
        self.now = 1780000400
        self.desk = PermitDesk(self.path, load_settings(), lambda: self.now)
        stage_initial(self.desk, load_scenario())
        self.query = load_scenario()['query']

    def request(self, **overrides):
        return self.desk.search(self.query | overrides, 'reader')

    def target(self):
        return self.request()['trail_entrances'][0]['identifier']

    def acknowledge(self, action, target=None):
        body = dict(request_id='first-look', action_id=action, item_id=target or self.target(),
                    kind='acknowledge')
        return self.desk.feedback('reader', body)

    def test_confirmed_visit_changes_later_ranking_and_receipt_cites_basis(self):
        first = self.request()
        before = [line['identifier'] for line in first['trail_entrances']]
        target = before[0]
        self.acknowledge('visit-1', target)
        self.now += 100
        later = self.request(request_id='second-look', at=self.now)
        basis = later['details']['visit_basis']
        self.assertIn(target, basis['applied'])
        self.assertEqual(basis['applied'][target]['count'], 1)
        self.assertEqual(basis['applied'][target]['basis'], 'visit_count')
        # The same confirmed entrance keeps its visit on the next ranking.
        self.assertTrue(any(line['identifier'] == target for line in later['trail_entrances']))

    def test_retry_of_same_visit_is_idempotent_through_rollback(self):
        target = self.target()
        first = self.acknowledge('visit-1', target)
        self.assertFalse(first['duplicate'])
        retry = self.acknowledge('visit-1', target)
        self.assertTrue(retry['duplicate'])
        # A roster correction restore must not double count the visit.
        self.now += 200
        self.desk.manage('restore', {'target_generation': 1, 'expected_generation': 1,
                                     'effective_at': self.now})
        again = self.request(request_id='after-restore', at=self.now)
        applied = again['details']['visit_basis']['applied']
        self.assertEqual(applied.get(target, {}).get('count', 0), 1)

    def test_withdrawn_visit_drops_out_of_ranking(self):
        target = self.target()
        self.acknowledge('visit-1', target)
        self.now += 50
        withdrawal = dict(request_id='first-look', action_id='withdraw-1', item_id=target,
                          kind='visit_withdraw', linked_action='visit-1')
        self.desk.feedback('reader', withdrawal)
        self.now += 10
        later = self.request(request_id='after-withdraw', at=self.now)
        applied = later['details']['visit_basis']['applied']
        self.assertNotIn(target, applied)
        with self.desk.ledger.transaction() as tx:
            rows = tx.sql.execute('SELECT COUNT(*) FROM visit_events').fetchone()[0]
            self.assertEqual(rows, 2)

    def test_withdrawal_requires_an_existing_confirmation(self):
        target = self.target()
        withdrawal = dict(request_id='first-look', action_id='withdraw-x', item_id=target,
                          kind='visit_withdraw', linked_action='ghost')
        with self.assertRaises(Problem) as error:
            self.desk.feedback('reader', withdrawal)
        self.assertEqual(error.exception.code, 'linked_action_missing')

    def test_empty_or_duplicate_handover_is_rejected(self):
        with self.assertRaises(Problem) as empty:
            self.desk.manage('handovers', {'expected_generation': 0, 'effective_at': self.now,
                                           'handovers': []})
        self.assertEqual(empty.exception.code, 'empty_handover')
        with self.assertRaises(Problem) as duplicate:
            self.desk.manage('handovers', {'expected_generation': 0, 'effective_at': self.now,
                                           'handovers': [handover('A', 'B', self.now),
                                                         handover('A', 'C', self.now)]})
        self.assertEqual(duplicate.exception.code, 'invalid_handover')

    def test_handover_stream_is_versioned_and_quarantines_ambiguous_visit(self):
        target = self.target()
        self.acknowledge('visit-1', target)
        # Renumber the visited entrance and give its old number to another segment
        # without completing the handover paperwork.
        self.now += 100
        payload = {'expected_generation': 0, 'effective_at': self.now,
                   'handovers': [handover(target, 'renumbered-segment', self.now,
                                          reused_by='different-segment')]}
        marker = self.desk.manage('handovers', payload)
        self.assertEqual(marker['edition']['generation'], 1)
        self.now += 50
        later = self.request(request_id='after-handover', at=self.now)
        quarantined = later['details']['visit_basis']['quarantined']
        self.assertIn(target, quarantined)
        self.assertEqual(quarantined[target]['state'], 'quarantined')

    def test_visits_follow_a_published_renumber_to_the_new_identifier(self):
        target = self.target()
        self.acknowledge('visit-1', target)
        new_id = target + '-renumbered'
        self.now += 100
        self.desk.manage('handovers', {'expected_generation': 0, 'effective_at': self.now,
                                       'handovers': [handover(target, new_id, self.now)]})
        # Without a catalog entry for the new identifier the chain lands in quarantine.
        self.now += 50
        later = self.request(request_id='after-renumber', at=self.now)
        quarantined = later['details']['visit_basis']['quarantined']
        self.assertIn(target, quarantined)
        self.assertEqual(quarantined[target]['reasons'], ['segment_not_in_catalog'])

    def test_catalog_renumber_plus_handover_carries_the_visit_end_to_end(self):
        target = self.target()
        self.acknowledge('visit-1', target)
        new_id = target + '-renumbered'
        self.now += 100
        # Publish the handover first, then move the catalog entry to the new number.
        self.desk.manage('handovers', {'expected_generation': 0, 'effective_at': self.now,
                                       'handovers': [handover(target, new_id, self.now)]})
        entry = next(change for change in load_scenario()['catalog']['changes']
                     if change['identifier'] == target)
        moved = dict(entry, identifier=new_id, sequence=2)
        self.desk.manage('stage', {'draft': 'renumber-draft', 'expected_generation': 1,
                                   'changes': [moved, {'operation': 'withdraw', 'sequence': 2,
                                                       'identifier': target}]})
        self.desk.manage('publish', {'draft': 'renumber-draft', 'effective_at': self.now})
        self.now += 20
        later = self.request(request_id='after-catalog-renumber', at=self.now)
        basis = later['details']['visit_basis']
        self.assertEqual(basis['quarantined'], {})
        self.assertIn(new_id, basis['applied'])
        self.assertEqual(basis['applied'][new_id]['count'], 1)
        self.assertEqual(basis['applied'][new_id]['observations'][0][2], f'{target}->{new_id}')


if __name__ == '__main__':
    unittest.main()
