# Content Monitoring & Flagging System

A Django + DRF backend that ingests content, scores keyword matches, and supports a human review workflow with suppression rules.

---

## Quick Start

```bash
# 1. Clone and enter the project
git clone <your-repo-url>
cd content_monitor

# 2. Create a virtual environment
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate

# 3. Install dependencies
pip install django djangorestframework requests

# 4. Apply migrations
python manage.py migrate

# 5. (Optional) Seed default keywords and run an initial scan
python manage.py seed_keywords

# 6. Start the development server
python manage.py runserver
```

The API is now available at `http://127.0.0.1:8000/`.  
Django Admin is at `http://127.0.0.1:8000/admin/` (create a superuser with `python manage.py createsuperuser`).

---

## Running Tests

```bash
python manage.py test monitor --verbosity=2
```

18 tests cover: scoring logic, suppression rules, keyword API, scan API, flag list/filter, and flag status update.

---

## API Reference

### `POST /keywords/`
Create a keyword to monitor.

```bash
curl -X POST http://127.0.0.1:8000/keywords/ \
  -H "Content-Type: application/json" \
  -d '{"name": "python"}'
```

### `GET /keywords/`
List all keywords.

```bash
curl http://127.0.0.1:8000/keywords/
```

### `POST /scan/`
Trigger a scan. Defaults to `mock` source. Optionally pass `"source": "newsapi"` if `NEWSAPI_KEY` is set in settings.

```bash
curl -X POST http://127.0.0.1:8000/scan/ \
  -H "Content-Type: application/json" \
  -d '{"source": "mock"}'
```

Response:
```json
{"source": "mock", "results": {"created": 5, "suppressed": 0, "resurfaced": 0, "unchanged": 0}}
```

### `GET /flags/`
List all flags. Optionally filter by status.

```bash
curl http://127.0.0.1:8000/flags/
curl http://127.0.0.1:8000/flags/?status=pending
curl http://127.0.0.1:8000/flags/?status=relevant
curl http://127.0.0.1:8000/flags/?status=irrelevant
```

### `PATCH /flags/{id}/`
Update the review status of a flag (`pending`, `relevant`, or `irrelevant`).

```bash
curl -X PATCH http://127.0.0.1:8000/flags/1/ \
  -H "Content-Type: application/json" \
  -d '{"status": "relevant"}'

curl -X PATCH http://127.0.0.1:8000/flags/2/ \
  -H "Content-Type: application/json" \
  -d '{"status": "irrelevant"}'
```

---

## Example Workflow

```bash
# 1. Add keywords
curl -X POST http://127.0.0.1:8000/keywords/ -H "Content-Type: application/json" -d '{"name": "django"}'
curl -X POST http://127.0.0.1:8000/keywords/ -H "Content-Type: application/json" -d '{"name": "python"}'
curl -X POST http://127.0.0.1:8000/keywords/ -H "Content-Type: application/json" -d '{"name": "automation"}'
curl -X POST http://127.0.0.1:8000/keywords/ -H "Content-Type: application/json" -d '{"name": "data pipeline"}'

# 2. Run a scan
curl -X POST http://127.0.0.1:8000/scan/ -H "Content-Type: application/json" -d '{"source": "mock"}'

# 3. Review flags
curl http://127.0.0.1:8000/flags/

# 4. Mark a flag irrelevant (suppresses it on future scans unless content changes)
curl -X PATCH http://127.0.0.1:8000/flags/1/ -H "Content-Type: application/json" -d '{"status": "irrelevant"}'

# 5. Run scan again – the irrelevant flag stays suppressed
curl -X POST http://127.0.0.1:8000/scan/ -H "Content-Type: application/json" -d '{"source": "mock"}'
```

---

## Content Source

**Used: Mock dataset** (`source = "mock"`)

A hardcoded list of 6 articles is defined in `monitor/services.py`. This was chosen to keep the assignment self-contained and runnable without any API keys.

**Optional: NewsAPI**  
Set `NEWSAPI_KEY = "your_key"` in `content_monitor/settings.py` and pass `"source": "newsapi"` to `/scan/`. The free tier provides up to 100 requests/day.

---

## Project Structure

```
content_monitor/
├── content_monitor/        # Django project settings and URLs
│   ├── settings.py
│   └── urls.py
├── monitor/                # Main application
│   ├── models.py           # Keyword, ContentItem, Flag
│   ├── serializers.py      # DRF serializers
│   ├── views.py            # API views (thin layer, delegates to services)
│   ├── services.py         # Business logic: scan, scoring, suppression
│   ├── admin.py            # Django admin registration
│   ├── tests.py            # 18 automated tests
│   └── management/
│       └── commands/
│           └── seed_keywords.py
├── db.sqlite3              # Auto-created SQLite database
└── README.md
```

---

## Scoring Logic

| Condition | Score |
|---|---|
| Exact whole-word match in title (case-insensitive) | 100 |
| Partial substring match in title (case-insensitive) | 70 |
| Keyword found only in body | 40 |
| No match | 0 (no flag created) |

---

## Suppression Logic

The suppression rule is implemented in `monitor/services._process_flag()` and `monitor/serializers.FlagStatusUpdateSerializer.update()`.

**How it works:**

1. When a reviewer patches a flag to `irrelevant`, the serializer saves `flag.suppressed_at_content_version = content_item.last_updated` — a snapshot of the content's version at that moment.

2. On subsequent scans, `_process_flag` checks: if `flag.status == irrelevant` and `content_item.last_updated <= flag.suppressed_at_content_version`, the flag is **suppressed** (skipped entirely).

3. If `content_item.last_updated > flag.suppressed_at_content_version` — meaning the content was updated after the flag was dismissed — the flag is **resurfaced**: reset to `pending` with a fresh score.

**Assumptions:**
- `ContentItem.last_updated` is treated as authoritative for detecting content changes. Two items with the same `(title, source)` are considered the same article.
- A flag that was `relevant` or `pending` is never suppressed, even across repeated scans — only `irrelevant` flags are.
- Patching a flag *back* from `irrelevant` to `pending` or `relevant` clears `suppressed_at_content_version`, so future irrelevant decisions start fresh.

---

## Deduplication

- `ContentItem` has a `unique_together` constraint on `(title, source)`. Re-scanning the same source never creates duplicate content items.
- `Flag` has a `unique_together` constraint on `(keyword, content_item)`. Re-scanning never creates duplicate flags.

---

## Trade-offs & Assumptions

| Decision | Rationale |
|---|---|
| SQLite | Sufficient for a self-contained assignment. Swap to Postgres by changing `DATABASES` in settings. |
| Mock dataset | Avoids requiring API keys. NewsAPI integration is also included and documented. |
| No authentication | Out of scope for this assignment. In production, add token or session auth. |
| Synchronous scan | The scan runs synchronously in the request. For production, move to Celery. |
| Whole-word regex for score=100 | Prevents "djangoproject" from scoring 100 for keyword "django". Partial match gives 70 instead, which is more accurate. |
