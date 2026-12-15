"""Re-use the same API acceptance cases against an isolated PostgreSQL schema."""
import os
import unittest
from unittest.mock import patch

from isolated_postgres import create_isolated_postgres
import test_outfit_coverage as coverage


@unittest.skipUnless(os.getenv('MODISH_ISOLATED_PG_RUNTIME'), 'Opt-in disposable PostgreSQL fixture')
class StylistPostgresTests(unittest.TestCase):
    def setUp(self):
        isolated = create_isolated_postgres(self, namespace='stylist')
        # The catalogue context creates and disposes its own SQLite engine in
        # normal tests. Keep HTTP, auth, data, assertions and sessions intact.
        engine = patch.object(coverage, 'create_engine', return_value=isolated.engine)
        engine.start()
        self.addCleanup(engine.stop)
        self.journey = coverage.TasteDeckOutfitCoverageTests()

    def test_change_shoes_save_and_resolve_url(self):
        self.journey.test_journey_through_replacement_save_and_merchant_link()

    def test_saved_alternatives_obey_sizes_and_stock(self):
        self.journey.test_unavailable_saved_shoe_has_only_verified_alternatives()

    def test_preference_edit_and_clear(self):
        self.journey.test_manual_preferences_survive_without_catalogue_and_can_be_cleared()
