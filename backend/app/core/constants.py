"""Shared application constants."""

# Must match the `school-logos` Supabase Storage bucket configuration.
ALLOWED_TYPES = {"image/png", "image/jpeg", "image/webp"}
MAX_SIZE_BYTES = 2 * 1024 * 1024  # 2 MB
