"""Leonardo AI video generation service."""
import os
import time
import logging
import requests
from datetime import datetime, timedelta
from typing import Optional

logger = logging.getLogger(__name__)

LEONARDO_V2_URL = "https://cloud.leonardo.ai/api/rest/v2"
LEONARDO_V1_URL = "https://cloud.leonardo.ai/api/rest/v1"
FIXED_DURATION = 6               # seconds — the only permitted value
FIXED_MODE     = 'RESOLUTION_720'  # locks Seedance to 720p pricing tier

VIDEO_MODEL_PROFILES: dict[str, dict] = {
    'seedance-1.0-lite': {
        'supports_audio':   False,
        'default_mode':     'RESOLUTION_720',
        'allowed_durations': [6],
        'priority':         1,   # ← default cheapest model
    },
    'seedance-1.0-pro-fast': {
        'supports_audio':   False,
        'default_mode':     'RESOLUTION_720',
        'allowed_durations': [6],
        'priority':         2,   # fallback if lite is unavailable
    },
    'kling-3.0': {
        'supports_audio':   True,
        'default_mode':     'RESOLUTION_720',
        'allowed_durations': [5, 6],
        'priority':         3,   # only used when audio is explicitly allowed
    },
}

_DEFAULT_MODEL_ID: str = min(
    VIDEO_MODEL_PROFILES,
    key=lambda m: VIDEO_MODEL_PROFILES[m]['priority'],
)

ALLOW_AUDIO_UPGRADE: bool = os.environ.get('ALLOW_AUDIO_UPGRADE', '').lower() == 'true'

ASPECT_RATIO_DIMS: dict[str, tuple[int, int]] = {
    '16:9': (1248, 704),   # 720p landscape
    '9:16': (704,  1248),  # 720p portrait  ← NOT 1088×1920
    '1:1':  (960,  960),   # 720p square
    '4:3':  (1120, 832),   # 720p standard
}
DEFAULT_ASPECT_RATIO = '16:9'

_PLACEHOLDER_VALUES = {
    'your_leonardo_api_key_here',
    'your-api-key-here',
    'placeholder',
    'changeme',
    'none',
    '',
}

_COOLDOWN_AUTH      = 3600   # 401 / 403 — bad key, long cooldown
_COOLDOWN_RATELIMIT = 120    # 429 — respect API back-off
_COOLDOWN_SERVER    = 60     # 5xx — transient server error


def _mask_key(key: str) -> str:
    """Return a safe masked representation of an API key for logging."""
    if not key or len(key) < 8:
        return '***'
    return f"{key[:6]}...{key[-4:]}"


def choose_best_video_profile(generate_audio: bool) -> dict:
    """Return the cheapest appropriate model profile for the requested settings.

    Args:
        generate_audio: Whether the caller wants audio.

    Returns a dict::

        {
            "model_id":      str,   # Leonardo model identifier
            "mode":          str,   # e.g. "RESOLUTION_720"
            "audio_enabled": bool,  # actual audio state (may be False even if requested)
            "audio_notice":  str | None,  # friendly note when audio was downgraded
        }

    Audio downgrade policy:
    - If generate_audio is False: always returns the cheapest non-audio model.
    - If generate_audio is True but ALLOW_AUDIO_UPGRADE is False: downgrades
      to cheapest non-audio model and sets audio_notice.
    - If generate_audio is True and ALLOW_AUDIO_UPGRADE is True: picks the
      cheapest audio-capable model (lowest priority number among those with
      supports_audio=True).
    """
    if not generate_audio:
        profile = VIDEO_MODEL_PROFILES[_DEFAULT_MODEL_ID]
        return {
            'model_id':      _DEFAULT_MODEL_ID,
            'mode':          profile['default_mode'],
            'audio_enabled': False,
            'audio_notice':  None,
        }

    if ALLOW_AUDIO_UPGRADE:
        audio_candidates = [
            mid for mid, p in VIDEO_MODEL_PROFILES.items()
            if p['supports_audio']
        ]
        if audio_candidates:
            best_audio_id = min(
                audio_candidates,
                key=lambda mid: VIDEO_MODEL_PROFILES[mid]['priority'],
            )
            profile = VIDEO_MODEL_PROFILES[best_audio_id]
            logger.info(
                f"Audio requested and ALLOW_AUDIO_UPGRADE=true — "
                f"using {best_audio_id} (priority {profile['priority']})"
            )
            return {
                'model_id':      best_audio_id,
                'mode':          profile['default_mode'],
                'audio_enabled': True,
                'audio_notice':  None,
            }

    profile = VIDEO_MODEL_PROFILES[_DEFAULT_MODEL_ID]
    logger.info(
        "Audio requested but ALLOW_AUDIO_UPGRADE is false or no audio profile "
        "available — falling back to cheapest non-audio model "
        f"({_DEFAULT_MODEL_ID})"
    )
    return {
        'model_id':      _DEFAULT_MODEL_ID,
        'mode':          profile['default_mode'],
        'audio_enabled': False,
        'audio_notice':  (
            "Âm thanh không khả dụng trong chế độ tiết kiệm. "
            "Video được tạo không có âm thanh để giữ chi phí thấp."
        ),
    }


class LeonardoKeyManager:
    """Manages multiple Leonardo API keys with round-robin rotation and cooldowns.

    Supports three env var formats (all combined and deduplicated):
      LEONARDO_API_KEY          — single key (backwards compatible)
      LEONARDO_API_KEYS         — comma-separated list
      LEONARDO_API_KEY_1, _2…   — individually numbered keys
    """

    def __init__(self):
        self.api_keys: list[str] = []
        self.current_index: int = 0
        self.key_usage: dict[str, int] = {}
        self.key_cooldown: dict[str, datetime | None] = {}
        self._load_api_keys()
        logger.info(f"LeonardoKeyManager initialised with {len(self.api_keys)} key(s)")

    def _load_api_keys(self):
        raw: list[str] = []

        single = os.environ.get('LEONARDO_API_KEY', '').strip()
        if single:
            split_single = [k.strip() for k in single.split(',') if k.strip()]
            valid_single = [
                k for k in split_single
                if k.lower() not in _PLACEHOLDER_VALUES
            ]
            raw.extend(valid_single)
            if valid_single:
                logger.info(
                    f"Loaded {len(valid_single)} key(s) from LEONARDO_API_KEY"
                )

        multi = os.environ.get('LEONARDO_API_KEYS', '')
        if multi:
            valid = [
                k.strip() for k in multi.split(',')
                if k.strip() and k.strip().lower() not in _PLACEHOLDER_VALUES
            ]
            raw.extend(valid)
            if valid:
                logger.info(f"Loaded {len(valid)} key(s) from LEONARDO_API_KEYS")

        i = 1
        while True:
            key = os.environ.get(f'LEONARDO_API_KEY_{i}', '').strip()
            if not key:
                break
            if key.lower() not in _PLACEHOLDER_VALUES:
                raw.append(key)
            i += 1
        if i > 1:
            logger.info(f"Scanned LEONARDO_API_KEY_1..{i - 1}")

        seen: set[str] = set()
        unique: list[str] = []
        for k in raw:
            if k not in seen:
                seen.add(k)
                unique.append(k)

        self.api_keys = unique
        for k in self.api_keys:
            self.key_usage[k] = 0
            self.key_cooldown[k] = None

        if not self.api_keys:
            logger.warning(
                "No Leonardo API keys loaded. "
                "Set LEONARDO_API_KEY or LEONARDO_API_KEYS in your .env file."
            )

    def get_next_key(self) -> str | None:
        """Return the next available (non-cooldown) key using round-robin."""
        if not self.api_keys:
            return None

        now   = datetime.now()
        total = len(self.api_keys)

        for _ in range(total):
            key            = self.api_keys[self.current_index]
            cooldown_until = self.key_cooldown.get(key)

            if cooldown_until and now < cooldown_until:
                self.current_index = (self.current_index + 1) % total
                continue

            if cooldown_until:
                self.key_cooldown[key] = None

            self.key_usage[key] = self.key_usage.get(key, 0) + 1
            logger.info(
                f"Using Leonardo key {self.current_index + 1}/{total} "
                f"({_mask_key(key)}) — used {self.key_usage[key]} time(s)"
            )
            self.current_index = (self.current_index + 1) % total
            return key

        logger.warning("All Leonardo keys are in cooldown — returning soonest-expiring key")
        return min(
            self.api_keys,
            key=lambda k: self.key_cooldown[k] if self.key_cooldown[k] else datetime.min,
        )

    def get_available_keys(self) -> list[str]:
        now = datetime.now()
        return [
            k for k in self.api_keys
            if not self.key_cooldown.get(k) or now >= self.key_cooldown[k]
        ]

    def mark_key_failed(
        self,
        api_key: str,
        cooldown_seconds: int = 60,
        reason: str = 'error',
    ):
        """Put a key into cooldown after a failure."""
        if api_key not in self.key_cooldown:
            return
        cooldown_until = datetime.now() + timedelta(seconds=cooldown_seconds)
        self.key_cooldown[api_key] = cooldown_until
        idx = self.api_keys.index(api_key) + 1 if api_key in self.api_keys else '?'
        logger.warning(
            f"Leonardo key {idx}/{len(self.api_keys)} ({_mask_key(api_key)}) "
            f"marked failed ({reason}), cooldown {cooldown_seconds}s "
            f"until {cooldown_until.strftime('%H:%M:%S')}"
        )

    def get_stats(self) -> dict:
        now = datetime.now()
        return {
            'total_keys':     len(self.api_keys),
            'available_keys': len(self.get_available_keys()),
            'keys': [
                {
                    'index':        i + 1,
                    'key_preview':  _mask_key(k),
                    'usage_count':  self.key_usage.get(k, 0),
                    'in_cooldown':  bool(
                        self.key_cooldown.get(k) and now < self.key_cooldown[k]
                    ),
                    'cooldown_until': (
                        self.key_cooldown[k].strftime('%H:%M:%S')
                        if self.key_cooldown.get(k) and now < self.key_cooldown[k]
                        else None
                    ),
                }
                for i, k in enumerate(self.api_keys)
            ],
        }

_leonardo_key_manager: LeonardoKeyManager | None = None


def get_leonardo_key_manager() -> LeonardoKeyManager:
    """Return (or lazily create) the global LeonardoKeyManager singleton."""
    global _leonardo_key_manager
    if _leonardo_key_manager is None:
        _leonardo_key_manager = LeonardoKeyManager()
    return _leonardo_key_manager

class LeonardoVideoService:
    """Video generation service backed by the Leonardo AI REST API.

    Uses the cheapest available model profile (see VIDEO_MODEL_PROFILES).
    Duration is always fixed at 6 seconds.

    API version notes
    -----------------
    - Submission uses /v2/generations (all current Seedance / Kling models)
    - Polling  uses /v1/generations/{generationId} (v1 status endpoint)

    Lifecycle
    ---------
    1. generate_video()       — selects profile, submits via v2, returns immediately
    2. check_video_status()   — polls via v1, normalises status
    3. poll_until_complete()  — blocking wrapper used by the retry endpoint
    """

    GENERATE_URL = f"{LEONARDO_V2_URL}/generations"
    POLL_URL = f"{LEONARDO_V1_URL}/generations"

    SUBMIT_TIMEOUT  = 20
    STATUS_TIMEOUT  = 8
    POLL_INTERVAL   = 8
    MAX_POLL_TIME   = 600
    def __init__(self):
        self.key_manager = get_leonardo_key_manager()
        if not self.key_manager.api_keys:
            raise ValueError(
                "No Leonardo API keys configured. "
                "Set LEONARDO_API_KEY or LEONARDO_API_KEYS in your environment."
            )

    def _headers(self, api_key: str) -> dict[str, str]:
        return {
            'Authorization': f'Bearer {api_key}',
            'Content-Type':  'application/json',
            'Accept':        'application/json',
        }

    def _resolve_dimensions(self, aspect_ratio: str) -> tuple[int, int]:
        return ASPECT_RATIO_DIMS.get(aspect_ratio, ASPECT_RATIO_DIMS[DEFAULT_ASPECT_RATIO])

    def _normalize_status(self, raw: str) -> str:
        mapping = {
            'PENDING':     'pending',
            'IN_PROGRESS': 'processing',
            'COMPLETE':    'completed',
            'FAILED':      'failed',
        }
        return mapping.get(raw.upper(), 'pending')

    def _extract_video_url(self, generation: dict) -> Optional[str]:
        """Extract video URL from a completed generation object.

        LEONARDO-API: for video (motion) generations the URL is at
          generations_by_pk.generated_images[0].motionMP4URL
        """
        try:
            if not generation or not isinstance(generation, dict):
                logger.debug("_extract_video_url: generation is None or not a dict")
                return None

            images = generation.get('generated_images')
            if not images:
                logger.debug("_extract_video_url: no generated_images found")
                return None

            if not isinstance(images, list) or len(images) == 0:
                logger.debug(f"_extract_video_url: images is not a list or empty: {type(images)}")
                return None

            first_image = images[0]
            if not isinstance(first_image, dict):
                logger.debug(f"_extract_video_url: first image is not a dict: {type(first_image)}")
                return None

            video_url = first_image.get('motionMP4URL')
            logger.debug(f"_extract_video_url: found video URL: {video_url}")
            return video_url

        except Exception as e:
            logger.error(f"_extract_video_url: unexpected error: {e}")
            return None

    def _extract_thumbnail_url(self, generation: dict) -> Optional[str]:
        """Extract thumbnail URL from a completed generation object.

        LEONARDO-API: the still/poster frame is at
          generations_by_pk.generated_images[0].url
        """
        try:
            if not generation or not isinstance(generation, dict):
                logger.debug("_extract_thumbnail_url: generation is None or not a dict")
                return None

            images = generation.get('generated_images')
            if not images:
                logger.debug("_extract_thumbnail_url: no generated_images found")
                return None

            if not isinstance(images, list) or len(images) == 0:
                logger.debug(f"_extract_thumbnail_url: images is not a list or empty: {type(images)}")
                return None

            first_image = images[0]
            if not isinstance(first_image, dict):
                logger.debug(f"_extract_thumbnail_url: first image is not a dict: {type(first_image)}")
                return None

            thumbnail_url = first_image.get('url')
            logger.debug(f"_extract_thumbnail_url: found thumbnail URL: {thumbnail_url}")
            return thumbnail_url

        except Exception as e:
            logger.error(f"_extract_thumbnail_url: unexpected error: {e}")
            return None

    def _handle_error_response(self, response: requests.Response, api_key: str) -> bool:
        """Apply cooldown based on HTTP status. Returns True if caller should retry."""
        status = response.status_code
        if status in (401, 403):
            self.key_manager.mark_key_failed(
                api_key, cooldown_seconds=_COOLDOWN_AUTH,
                reason=f'HTTP {status}'
            )
            return True
        if status == 429:
            retry_after = int(response.headers.get('Retry-After', _COOLDOWN_RATELIMIT))
            self.key_manager.mark_key_failed(
                api_key, cooldown_seconds=retry_after, reason='rate limit'
            )
            return True
        if status >= 500:
            self.key_manager.mark_key_failed(
                api_key, cooldown_seconds=_COOLDOWN_SERVER,
                reason=f'server error {status}'
            )
            return True
        return False

    def generate_video(
        self,
        prompt: str,
        aspect_ratio: str = '16:9',
        generate_audio: bool = False,
    ) -> dict:
        """Submit a video generation request to Leonardo using the cheapest profile.

        LEONARDO-API: Uses POST /v2/generations.
        Example payload for seedance-1.0-lite without audio::

            {
                "model": "seedance-1.0-lite",
                "public": false,
                "parameters": {
                    "prompt": "...",
                    "duration": 6,
                    "mode": "RESOLUTION_720",
                    "width": 1248,
                    "height": 704,
                    "prompt_enhance": "OFF"
                }
            }

        When audio is enabled via an audio-capable model, the parameters
        block additionally includes ``"motion_has_audio": true``.

        Returns immediately — does NOT block/poll. The caller must use
        check_video_status() or poll_until_complete() to wait for the result.

        Returns:
            {
                "request_id":    str,
                "status":        "pending",
                "video_url":     None,
                "thumbnail_url": None,
                "error":         None,
                "provider":      "leonardo",
                "model_name":    str,   # actually chosen model
                "audio_enabled": bool,
                "audio_notice":  str | None,
            }
        """
        profile_result = choose_best_video_profile(generate_audio)
        model_id       = profile_result['model_id']
        mode           = profile_result['mode']
        audio_enabled  = profile_result['audio_enabled']
        audio_notice   = profile_result['audio_notice']

        width, height = self._resolve_dimensions(aspect_ratio)

        parameters: dict = {
            'prompt':         prompt,
            'duration':       FIXED_DURATION,
            'mode':           mode,
            'width':          width,
            'height':         height,
            'prompt_enhance': 'OFF',
        }

        if audio_enabled:
            parameters['motion_has_audio'] = True

        payload = {
            'model':      model_id,
            'public':     False,
            'parameters': parameters,
        }

        logger.info(
            f"Leonardo create request: model={model_id} duration={FIXED_DURATION} "
            f"mode={mode} width={width} height={height} aspect_ratio={aspect_ratio} "
            f"audio={audio_enabled} endpoint={self.GENERATE_URL}"
        )
        if audio_notice:
            logger.info(f"Audio downgrade notice: {audio_notice}")

        api_key = self.key_manager.get_next_key()
        if not api_key:
            raise RuntimeError("No Leonardo API keys available")

        try:
            response = requests.post(
                self.GENERATE_URL,
                headers=self._headers(api_key),
                json=payload,
                timeout=self.SUBMIT_TIMEOUT,
            )
        except requests.exceptions.Timeout:
            raise RuntimeError(
                "Leonardo generation submission timed out. "
                "NOT retrying to avoid duplicate paid generations. "
                "If no generation appears, you may manually submit again."
            )
        except requests.exceptions.ConnectionError as exc:
            raise RuntimeError(
                "Leonardo generation submission failed (connection error). "
                "NOT retrying to avoid duplicate paid generations."
            )
        except Exception as exc:
            raise RuntimeError(f"Unexpected error submitting to Leonardo: {exc}") from exc

        if not response.ok:
            self._handle_error_response(response, api_key)
            try:
                detail = response.json()
            except Exception:
                detail = response.text
            raise RuntimeError(
                f"Leonardo v2 returned HTTP {response.status_code}: {detail}"
            )

        try:
            result = response.json()
        except Exception as json_err:
            raise RuntimeError(
                f"Leonardo v2 returned invalid JSON response: {json_err}"
            ) from json_err

        if not result or not isinstance(result, dict):
            raise RuntimeError(
                f"Leonardo v2 returned empty or invalid response: {result}"
            )

        logger.debug(f"Leonardo v2 response keys: {list(result.keys())}")

        generation_id = None
        if result.get('generate') and isinstance(result.get('generate'), dict):
            generation_id = result['generate'].get('generationId')
        elif result.get('motionVideoGenerationJob') and isinstance(result.get('motionVideoGenerationJob'), dict):
            generation_id = result['motionVideoGenerationJob'].get('generationId')
        elif result.get('sdGenerationJob') and isinstance(result.get('sdGenerationJob'), dict):
            generation_id = result['sdGenerationJob'].get('generationId')
        else:
            generation_id = result.get('generationId')

        if not generation_id:
            raise RuntimeError(
                f"Leonardo v2 did not return a generationId. "
                f"Response: {str(result)[:300]}"
            )

        logger.info(
            f"Leonardo v2 generation accepted — model={model_id} "
            f"generationId={generation_id}"
        )
        return {
            'request_id':    generation_id,
            'status':        'pending',
            'video_url':     None,
            'thumbnail_url': None,
            'error':         None,
            'provider':      'leonardo',
            'model_name':    model_id,
            'audio_enabled': audio_enabled,
            'audio_notice':  audio_notice,
        }

    def check_video_status(self, generation_id: str) -> dict:
        """Query the v1 generations endpoint for current status.

        LEONARDO-API: GET /v1/generations/{generationId}
        Response structure::

            {
                "generations_by_pk": {
                    "status": "COMPLETE",
                    "generated_images": [
                        {
                            "motionMP4URL": "https://cdn.leonardo.ai/.../output.mp4",
                            "url":          "https://cdn.leonardo.ai/.../thumb.jpg",
                            "motion":       true,
                            "motionModel":  "seedance-1.0-lite"
                        }
                    ]
                }
            }

        Never raises — returns status='processing' on transient errors
        so frontend polling continues rather than terminating early.
        """
        logger.debug(f"Checking video status for generation_id: {generation_id}")

        api_key = self.key_manager.get_next_key()
        if not api_key:
            logger.error("No API keys available for status check")
            return self._error_result(generation_id, "No API keys available")

        try:
            url = f"{self.POLL_URL}/{generation_id}"
            logger.debug(f"Making status request to: {url}")

            response = requests.get(
                url,
                headers=self._headers(api_key),
                timeout=self.STATUS_TIMEOUT,
            )

            logger.debug(f"Status response: {response.status_code} - {response.headers}")

            if response.status_code in (401, 403):
                logger.warning(f"Auth error in status check: {response.status_code}")
                self.key_manager.mark_key_failed(
                    api_key, cooldown_seconds=_COOLDOWN_AUTH,
                    reason=f'HTTP {response.status_code}'
                )
                return self._error_result(
                    generation_id,
                    f"Authentication error: HTTP {response.status_code}"
                )

            if response.status_code == 404:
                logger.warning(f"Generation not found: {generation_id}")
                return self._error_result(generation_id, "Generation not found on Leonardo")

            if response.status_code == 429:
                retry_after = int(
                    response.headers.get('Retry-After', _COOLDOWN_RATELIMIT)
                )
                self.key_manager.mark_key_failed(
                    api_key, cooldown_seconds=retry_after, reason='rate limit'
                )
                return {
                    'request_id': generation_id, 'status': 'processing',
                    'video_url': None, 'thumbnail_url': None, 'error': None,
                }

            response.raise_for_status()

            try:
                data = response.json()
                logger.debug(f"Parsed status data: {type(data)} - {data}")
            except Exception as json_err:
                logger.error(f"Failed to parse JSON from Leonardo status API: {json_err}")
                logger.debug(f"Raw response text: {response.text}")
                return {
                    'request_id': generation_id, 'status': 'processing',
                    'video_url': None, 'thumbnail_url': None, 'error': None,
                }

            if not data or not isinstance(data, dict):
                logger.warning(f"Leonardo returned invalid data: {data}")
                return {
                    'request_id': generation_id, 'status': 'processing',
                    'video_url': None, 'thumbnail_url': None, 'error': None,
                }

            logger.debug(f"Processing status data keys: {list(data.keys()) if isinstance(data, dict) else 'Not a dict'}")

            generation = data.get('generations_by_pk', {})
            logger.debug(f"Generation data: {type(generation)} - {generation}")

            if not generation:
                logger.warning(f"No generations_by_pk found in response for {generation_id}")
                return {
                    'request_id': generation_id, 'status': 'processing',
                    'video_url': None, 'thumbnail_url': None, 'error': None,
                }

            raw_status = generation.get('status', 'PENDING')
            logger.debug(f"Raw status: {raw_status}")
            status = self._normalize_status(raw_status)
            logger.debug(f"Normalized status: {status}")

            video_url     = None
            thumbnail_url = None
            error_msg     = None

            if status == 'completed':
                logger.debug("Status is completed, extracting URLs...")
                video_url     = self._extract_video_url(generation)
                thumbnail_url = self._extract_thumbnail_url(generation)
                logger.debug(f"Extracted URLs - video: {video_url}, thumbnail: {thumbnail_url}")
                if not video_url:
                    logger.warning(
                        f"Generation {generation_id} is COMPLETE but no motionMP4URL found. "
                        f"images: {generation.get('generated_images', [])}"
                    )

            elif status == 'failed':
                logger.debug("Status is failed, extracting error message...")
                error_msg = (
                    generation.get('failureReason')
                    or generation.get('error')
                    or 'Generation failed (no reason provided)'
                )
                logger.debug(f"Extracted error: {error_msg}")

            logger.debug(
                f"generation={generation_id} raw={raw_status!r} normalised={status!r}"
            )

            return {
                'request_id':    generation_id,
                'status':        status,
                'video_url':     video_url,
                'thumbnail_url': thumbnail_url,
                'error':         error_msg,
            }

        except requests.exceptions.RequestException as exc:
            logger.warning(
                f"Network error polling Leonardo {generation_id}: {exc}"
            )
            return {
                'request_id': generation_id, 'status': 'processing',
                'video_url': None, 'thumbnail_url': None, 'error': None,
            }

        except Exception as exc:
            logger.error(f"Unexpected error checking Leonardo status: {exc}")
            return self._error_result(generation_id, str(exc))

    def poll_until_complete(
        self,
        generation_id: str,
        max_wait: int = MAX_POLL_TIME,
    ) -> dict:
        """Block until a generation finishes or times out.

        Use check_video_status() in route handlers for non-blocking operation.
        This method is intended for the retry endpoint where synchronous
        completion is acceptable.
        """
        start = time.time()
        logger.info(
            f"Synchronous poll: generation={generation_id}, "
            f"max_wait={max_wait}s, interval={self.POLL_INTERVAL}s"
        )

        while True:
            elapsed = time.time() - start
            if elapsed > max_wait:
                raise RuntimeError(
                    f"Generation {generation_id} timed out after {max_wait}s"
                )

            result = self.check_video_status(generation_id)
            status = result.get('status')

            if status == 'completed':
                logger.info(f"Generation {generation_id} completed in {elapsed:.0f}s")
                return result

            if status == 'failed':
                raise RuntimeError(
                    f"Generation {generation_id} failed: {result.get('error', 'unknown')}"
                )

            logger.debug(
                f"Generation {generation_id} still {status!r} "
                f"— sleeping {self.POLL_INTERVAL}s (elapsed {elapsed:.0f}s)"
            )
            time.sleep(self.POLL_INTERVAL)

    @staticmethod
    def _error_result(generation_id: str, error: str) -> dict:
        return {
            'request_id':    generation_id,
            'status':        'failed',
            'video_url':     None,
            'thumbnail_url': None,
            'error':         error,
        }
