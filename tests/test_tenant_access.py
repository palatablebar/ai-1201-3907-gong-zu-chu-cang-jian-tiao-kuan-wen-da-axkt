from dataclasses import replace

from cellarnote.tenant_access.service import available, eligible_revision
from cellarnote.model import Request
from tests.fixture import Base, QUERY, SAMPLE


class TestVisibility(Base):
    def setUp(self):
        super().setUp()
        self.publish()
        self.request = Request.parse(QUERY)
        self.view = self.desk.catalog.read()

    def test_hidden_sibling_does_not_leave_reason(self):
        allowed, filtered = available(self.view, self.request)
        self.assertIn('first', allowed)
        self.assertNotIn('private', allowed)
        self.assertFalse(any('private' in x.lower() for x in filtered))

    def test_live_hold_denies_visible_item(self):
        self.hold(1)
        allowed, filtered = available(self.desk.catalog.read(), self.request)
        self.assertNotIn('first', allowed)
        self.assertEqual(filtered['LIVE_HOLD'], 1)

    def test_reversed_region_not_enumerable(self):
        wrong = replace(self.request, region='remote')
        self.assertEqual(available(self.view, wrong), ({}, {}))

    def test_explicit_end_is_exclusive(self):  # TRAP-23
        ends = self.view.rows['first']['ends']
        request = replace(self.request, at=ends)
        present, reasons = available(self.view, request)
        self.assertNotIn('first', present)
        self.assertGreater(reasons['OUTSIDE_VALIDITY'], 0)

    def test_revision_check_must_agree_with_current_row(self):
        self.assertIsNone(eligible_revision(self.view, self.request, 'first', 2))
        self.assertEqual(eligible_revision(self.view, self.request, 'first', 1)['key'], 'first')

    def test_rollback_keeps_frozen_revision_out_of_answer(self):
        self.desk.catalog.hold({'expected_epoch': 1, 'key': 'first', 'revision': 1,
                                'blocked': True, 'reason': 'desk verification'})
        self.desk.catalog.promote({'expected_epoch': 2, 'records': [SAMPLE | {'revision': 2}]})
        self.desk.catalog.hold({'expected_epoch': 3, 'key': 'first', 'revision': 2,
                                'blocked': False, 'reason': 'thaw rev2 only'})
        self.desk.catalog.restore({'expected_epoch': 4, 'version': 1})
        answer = self.desk.find(QUERY | {'request_id': 'after-rollback'})
        self.assertEqual(answer['version'], 1)
        self.assertNotIn('first', [item['key'] for item in answer['items']])

    def test_explicit_denial_overrides_grant(self):  # TRAP-19
        row = self.view.rows['first'] | {'attributes': {'audience':'tenant'}}
        grants = [{'code':'tenant','decision':'include'},{'code':'tenant','decision':'exclude','roles':['desk']}]
        data = replace(self.view, policy={'guard':{'audiences':grants}},rows={'first':row})
        self.assertIn('first', available(data, self.request)[0])
        who = replace(self.request, roles=('desk',))
        self.assertEqual(available(data, who), ({},{}))
