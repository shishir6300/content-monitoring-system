"""
Automated tests for the content monitoring system.
Run with: python manage.py test monitor
"""
from datetime import datetime, timezone, timedelta
from django.test import TestCase
from rest_framework.test import APIClient

from .models import Keyword, ContentItem, Flag
from .services import _score, run_scan, _process_flag


# ---------------------------------------------------------------------------
# Unit tests: scoring function
# ---------------------------------------------------------------------------

class ScoringTests(TestCase):
    def test_exact_title_match(self):
        self.assertEqual(_score("django", "Learn Django Fast", "some body"), 100)

    def test_partial_title_match(self):
        # 'djangoproject' contains 'django' but isn't a whole word
        self.assertEqual(_score("django", "djangoproject tutorial", "body"), 70)

    def test_body_only_match(self):
        self.assertEqual(_score("python", "Cooking Tips", "Python is great for automation"), 40)

    def test_no_match(self):
        self.assertEqual(_score("django", "Cooking Tips", "Best recipes ever"), 0)

    def test_case_insensitive(self):
        self.assertEqual(_score("PYTHON", "Python tutorial", "body"), 100)


# ---------------------------------------------------------------------------
# Unit tests: suppression logic
# ---------------------------------------------------------------------------

class SuppressionTests(TestCase):
    def setUp(self):
        self.kw = Keyword.objects.create(name="django")
        self.item = ContentItem.objects.create(
            title="Django tutorial",
            source="mock",
            body="Django is great",
            last_updated=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )

    def test_suppressed_flag_not_recreated(self):
        flag = Flag.objects.create(
            keyword=self.kw,
            content_item=self.item,
            score=100,
            status=Flag.STATUS_IRRELEVANT,
            suppressed_at_content_version=self.item.last_updated,
        )
        stats = {"created": 0, "suppressed": 0, "resurfaced": 0, "unchanged": 0}
        _process_flag(self.kw, self.item, 100, stats)
        self.assertEqual(stats["suppressed"], 1)
        flag.refresh_from_db()
        self.assertEqual(flag.status, Flag.STATUS_IRRELEVANT)

    def test_content_change_resurfaces_flag(self):
        Flag.objects.create(
            keyword=self.kw,
            content_item=self.item,
            score=100,
            status=Flag.STATUS_IRRELEVANT,
            suppressed_at_content_version=self.item.last_updated,
        )
        # Simulate content update
        self.item.last_updated = datetime(2026, 2, 1, tzinfo=timezone.utc)
        self.item.save()

        stats = {"created": 0, "suppressed": 0, "resurfaced": 0, "unchanged": 0}
        _process_flag(self.kw, self.item, 100, stats)
        self.assertEqual(stats["resurfaced"], 1)

        flag = Flag.objects.get(keyword=self.kw, content_item=self.item)
        self.assertEqual(flag.status, Flag.STATUS_PENDING)

    def test_new_flag_created(self):
        stats = {"created": 0, "suppressed": 0, "resurfaced": 0, "unchanged": 0}
        _process_flag(self.kw, self.item, 100, stats)
        self.assertEqual(stats["created"], 1)
        self.assertTrue(Flag.objects.filter(keyword=self.kw, content_item=self.item).exists())


# ---------------------------------------------------------------------------
# API tests
# ---------------------------------------------------------------------------

class KeywordAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_create_keyword(self):
        resp = self.client.post("/keywords/", {"name": "python"}, format="json")
        self.assertEqual(resp.status_code, 201)
        self.assertEqual(resp.data["name"], "python")

    def test_duplicate_keyword_rejected(self):
        Keyword.objects.create(name="python")
        resp = self.client.post("/keywords/", {"name": "python"}, format="json")
        self.assertEqual(resp.status_code, 400)

    def test_list_keywords(self):
        Keyword.objects.create(name="django")
        resp = self.client.get("/keywords/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)


class ScanAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        Keyword.objects.create(name="django")
        Keyword.objects.create(name="python")

    def test_scan_creates_flags(self):
        resp = self.client.post("/scan/", {"source": "mock"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("results", resp.data)
        self.assertGreater(Flag.objects.count(), 0)

    def test_scan_no_keywords(self):
        Keyword.objects.all().delete()
        resp = self.client.post("/scan/", {"source": "mock"}, format="json")
        self.assertEqual(resp.status_code, 400)


class FlagAPITests(TestCase):
    def setUp(self):
        self.client = APIClient()
        kw = Keyword.objects.create(name="django")
        item = ContentItem.objects.create(
            title="Django Rocks",
            source="mock",
            body="All about Django",
            last_updated=datetime(2026, 1, 1, tzinfo=timezone.utc),
        )
        self.flag = Flag.objects.create(keyword=kw, content_item=item, score=100)

    def test_list_flags(self):
        resp = self.client.get("/flags/")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)

    def test_filter_flags_by_status(self):
        resp = self.client.get("/flags/?status=pending")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 1)

        resp = self.client.get("/flags/?status=relevant")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(resp.data), 0)

    def test_patch_flag_to_relevant(self):
        resp = self.client.patch(f"/flags/{self.flag.id}/", {"status": "relevant"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.data["status"], "relevant")

    def test_patch_flag_to_irrelevant_sets_suppression_version(self):
        resp = self.client.patch(f"/flags/{self.flag.id}/", {"status": "irrelevant"}, format="json")
        self.assertEqual(resp.status_code, 200)
        self.flag.refresh_from_db()
        self.assertIsNotNone(self.flag.suppressed_at_content_version)
        self.assertEqual(
            self.flag.suppressed_at_content_version,
            self.flag.content_item.last_updated,
        )

    def test_patch_invalid_status(self):
        resp = self.client.patch(f"/flags/{self.flag.id}/", {"status": "unknown"}, format="json")
        self.assertEqual(resp.status_code, 400)
