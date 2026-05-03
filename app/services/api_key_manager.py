"""API Key Manager for rotating between multiple Gemini API keys."""
import os
import logging
from datetime import datetime, timedelta

logger = logging.getLogger(__name__)

_PLACEHOLDER_VALUES = {
    'your_gemini_api_key_here',
    'your-api-key-here',
    'placeholder',
    'changeme',
    'none',
    '',
}


def _mask_key(key: str) -> str:
    """Return a masked representation of an API key safe for logging."""
    if not key or len(key) < 8:
        return '***'
    return f"{key[:6]}...{key[-4:]}"


class APIKeyManager:
    """Manages multiple API keys and rotates between them to avoid rate limits."""

    def __init__(self):
        """Initialize API key manager with keys from environment."""
        self.api_keys: list[str] = []
        self.current_index: int = 0
        self.key_usage: dict[str, int] = {}
        self.key_cooldown: dict[str, datetime | None] = {}

        self._load_api_keys()

        logger.info(f"API Key Manager initialized with {len(self.api_keys)} key(s)")

    def _load_api_keys(self):
        """Load API keys from environment variables.

        Supported formats (all combined and deduplicated):
          - GEMINI_API_KEY          – single key (backward compatible)
          - GEMINI_API_KEYS         – comma-separated list
          - GEMINI_API_KEY_1, _2 … – individual numbered keys
        """
        raw: list[str] = []

        single = os.environ.get('GEMINI_API_KEY', '').strip()
        if single and single.lower() not in _PLACEHOLDER_VALUES:
            raw.append(single)
            logger.info("Loaded 1 key from GEMINI_API_KEY")

        multi = os.environ.get('GEMINI_API_KEYS', '')
        if multi:
            parsed = [k.strip() for k in multi.split(',')]
            valid = [k for k in parsed if k and k.lower() not in _PLACEHOLDER_VALUES]
            raw.extend(valid)
            if valid:
                logger.info(f"Loaded {len(valid)} key(s) from GEMINI_API_KEYS")

        i = 1
        while True:
            key = os.environ.get(f'GEMINI_API_KEY_{i}', '').strip()
            if not key:
                break
            if key.lower() not in _PLACEHOLDER_VALUES:
                raw.append(key)
            i += 1
        if i > 1:
            logger.info(f"Scanned GEMINI_API_KEY_1..{i - 1} for additional keys")

        seen: set[str] = set()
        unique: list[str] = []
        for key in raw:
            if key not in seen:
                seen.add(key)
                unique.append(key)

        self.api_keys = unique

        for key in self.api_keys:
            self.key_usage[key] = 0
            self.key_cooldown[key] = None

        if not self.api_keys:
            logger.warning(
                "No Gemini API keys loaded. "
                "Configure GEMINI_API_KEY or GEMINI_API_KEYS in your .env file."
            )

    def get_next_key(self) -> str | None:
        """Return the next available (non-cooldown) API key using round-robin.

        If all keys are in cooldown, returns the key whose cooldown expires
        soonest so the caller can still attempt a request.

        Returns:
            str | None: API key, or None if no keys are configured at all.
        """
        if not self.api_keys:
            logger.error("No API keys available")
            return None

        now = datetime.now()
        total = len(self.api_keys)

        for _ in range(total):
            key = self.api_keys[self.current_index]
            cooldown_until = self.key_cooldown.get(key)

            if cooldown_until and now < cooldown_until:
                logger.debug(
                    f"Key {self.current_index + 1}/{total} "
                    f"({_mask_key(key)}) in cooldown until "
                    f"{cooldown_until.strftime('%H:%M:%S')}, skipping"
                )
                self.current_index = (self.current_index + 1) % total
                continue

            if cooldown_until:
                self.key_cooldown[key] = None

            self.key_usage[key] = self.key_usage.get(key, 0) + 1
            logger.info(
                f"Using key {self.current_index + 1}/{total} "
                f"({_mask_key(key)}) — used {self.key_usage[key]} time(s)"
            )
            self.current_index = (self.current_index + 1) % total
            return key

        logger.warning("All API keys are in cooldown — returning soonest-expiring key")
        return min(
            self.api_keys,
            key=lambda k: self.key_cooldown[k] if self.key_cooldown[k] else datetime.min,
        )

    def get_available_keys(self) -> list[str]:
        """Return keys that are not currently in cooldown."""
        now = datetime.now()
        return [
            k for k in self.api_keys
            if not self.key_cooldown.get(k) or now >= self.key_cooldown[k]
        ]

    def mark_key_failed(
        self,
        api_key: str,
        cooldown_seconds: int = 60,
        reason: str = 'rate limit',
    ):
        """Put an API key into cooldown after a failure.

        Args:
            api_key:          The key that failed.
            cooldown_seconds: Seconds to wait before this key is retried.
            reason:           Short label for log messages (never logs the full key).
        """
        if api_key not in self.key_cooldown:
            return

        cooldown_until = datetime.now() + timedelta(seconds=cooldown_seconds)
        self.key_cooldown[api_key] = cooldown_until

        key_idx = self.api_keys.index(api_key) + 1 if api_key in self.api_keys else '?'
        logger.warning(
            f"Key {key_idx}/{len(self.api_keys)} ({_mask_key(api_key)}) "
            f"marked failed ({reason}), cooldown {cooldown_seconds}s "
            f"until {cooldown_until.strftime('%H:%M:%S')}"
        )

    def mark_key_rate_limited(self, api_key: str, cooldown_seconds: int = 60):
        """Backward-compatible alias for mark_key_failed with reason='rate limit'."""
        self.mark_key_failed(api_key, cooldown_seconds=cooldown_seconds, reason='rate limit')

    def get_stats(self) -> dict:
        """Return usage statistics for all API keys."""
        now = datetime.now()
        stats = {
            'total_keys': len(self.api_keys),
            'available_keys': len(self.get_available_keys()),
            'current_key_index': self.current_index + 1 if self.api_keys else 0,
            'keys': [],
        }

        for i, key in enumerate(self.api_keys):
            cooldown_until = self.key_cooldown.get(key)
            in_cooldown = bool(cooldown_until and now < cooldown_until)
            stats['keys'].append({
                'index': i + 1,
                'key_preview': _mask_key(key),
                'usage_count': self.key_usage.get(key, 0),
                'in_cooldown': in_cooldown,
                'cooldown_until': (
                    cooldown_until.strftime('%H:%M:%S')
                    if in_cooldown else None
                ),
            })

        return stats

_api_key_manager: APIKeyManager | None = None


def get_api_key_manager() -> APIKeyManager:
    """Return (or lazily create) the global APIKeyManager instance."""
    global _api_key_manager
    if _api_key_manager is None:
        _api_key_manager = APIKeyManager()
    return _api_key_manager
