"""Shared application constants."""

# Must match the `school-logos` Supabase Storage bucket configuration.
ALLOWED_TYPES = {"image/png", "image/jpeg", "image/webp"}
MAX_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB

# Modules exposed by the API. To ship a new module later, add its key here
# (e.g. "lesson_notes") — the DB check constraint in 042_school_modules.sql
# already permits it, so no other code or migration is needed.
ALLOWED_MODULE_KEYS = ("report_cards",)
