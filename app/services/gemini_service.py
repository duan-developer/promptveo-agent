"""Gemini AI service for prompt optimization."""
import json
import logging
import re
import google.generativeai as genai
from app.services.api_key_manager import get_api_key_manager

logger = logging.getLogger(__name__)

_RETRYABLE_KEYWORDS = (
    'rate limit', 'quota', '429',
    'resource_exhausted',               # gRPC quota exhausted
    '503', 'service unavailable', 'unavailable',
    'internal', 'server error',
    'deadline exceeded', 'timeout',
)

_KEY_ERROR_KEYWORDS = (
    'api key', 'invalid key', 'api_key_invalid', 'api_key not valid',
    'permission', 'permission_denied', 'forbidden', 'not authorized',
    'access denied', '401', '403',
)


class GeminiService:
    """Service for interacting with Google Gemini AI."""

    _VIETNAMESE_CHAR_PATTERN = re.compile(r"[àáạảãăằắặẳẵâầấậẩẫđèéẹẻẽêềếệểễìíịỉĩòóọỏõôồốộổỗơờớợởỡùúụủũưừứựửữỳýỵỷỹ]", re.IGNORECASE)
    _VIETNAMESE_WORDS = {
        'tạo', 'viết', 'giúp', 'hãy', 'cho', 'một', 'cảnh', 'con', 'mèo', 'chó',
        'người', 'đàn', 'ông', 'phụ', 'nữ', 'bé', 'trai', 'gái', 'trong', 'với',
        'ánh', 'sáng', 'bầu', 'trời', 'biển', 'rừng', 'núi', 'thành', 'phố', 'buổi',
        'hoàng', 'hôn', 'bình', 'minh', 'đi', 'đứng', 'ngồi', 'chạy', 'bay', 'quay',
        'góc', 'máy', 'video', 'phim', 'khung', 'hình', 'tỉ', 'lệ', 'phong', 'cách',
        'tâm', 'trạng', 'kịch', 'tính', 'mô', 'tả', 'ý', 'tưởng', 'tiếng', 'việt'
    }
    _ENGLISH_WORDS = {
        'create', 'write', 'make', 'generate', 'cat', 'dog', 'person', 'man', 'woman',
        'boy', 'girl', 'scene', 'with', 'light', 'lighting', 'camera', 'shot', 'video',
        'film', 'style', 'mood', 'sunset', 'sunrise', 'ocean', 'forest', 'city', 'prompt',
        'cinematic', 'dramatic', 'portrait', 'walking', 'running', 'flying', 'english'
    }

    def __init__(self):
        """Set up the service.  Raises ValueError if no API keys are configured."""
        self.key_manager = get_api_key_manager()

        if not self.key_manager.api_keys:
            raise ValueError(
                "GEMINI_API_KEY environment variable not set. "
                "Please check your .env file."
            )

        self.model_names = [
            "models/gemini-2.5-flash-lite",
            'models/gemini-flash-latest',
            "models/gemini-2.5-flash",
            "models/gemini-2.5-pro",
            "models/gemini-3.1-flash-lite-preview",
            "models/gemini-3-flash-preview",
        ]

        self.generation_config = {
            'temperature': 0.35,
            'top_p': 0.8,
            'top_k': 20,
            'max_output_tokens': 2048,
        }

        self.api_key: str = self.key_manager.get_next_key()
        self.model = None
        self._configure_model(self.api_key)

    @staticmethod
    def _mask_key(key: str) -> str:
        """Return a log-safe masked representation of an API key."""
        if not key or len(key) < 8:
            return '***'
        return f"{key[:6]}...{key[-4:]}"

    def _configure_model(self, api_key: str) -> bool:
        """Configure genai with *api_key* and attempt to load the first working model.

        Returns True on success, False if no model could be loaded.
        Updates self.api_key and self.model on success.
        """
        try:
            genai.configure(api_key=api_key)
            for model_name in self.model_names:
                try:
                    model = genai.GenerativeModel(model_name)
                    self.api_key = api_key
                    self.model = model
                    logger.info(
                        f"Configured model {model_name} "
                        f"with key {self._mask_key(api_key)}"
                    )
                    return True
                except Exception as exc:
                    logger.debug(f"Model {model_name} unavailable: {exc}")
                    continue
        except Exception as exc:
            logger.warning(
                f"genai.configure failed for key {self._mask_key(api_key)}: {exc}"
            )
        return False

    def _call_gemini_with_model_fallback(self, api_key: str, prompt: str) -> str:
        """Try the request against each configured model for a single API key."""
        genai.configure(api_key=api_key)

        last_error: Exception | None = None
        masked = self._mask_key(api_key)

        for model_name in self.model_names:
            try:
                model = genai.GenerativeModel(model_name)
                self.api_key = api_key
                self.model = model
                logger.info(
                    f"Calling Gemini with key {masked}, model {model_name}"
                )
                response = model.generate_content(
                    prompt,
                    generation_config=self.generation_config,
                )
                logger.info(
                    f"Gemini call succeeded with key {masked}, model {model_name}"
                )
                return response.text
            except Exception as exc:
                last_error = exc
                error_str = str(exc).lower()

                if self._is_key_error(error_str):
                    logger.error(
                        f"Key {masked} rejected on model {model_name}: {str(exc)[:120]}"
                    )
                    raise

                if self._is_retryable(error_str):
                    logger.warning(
                        f"Model fallback on key {masked}: {model_name} failed with "
                        f"retryable error: {str(exc)[:120]}"
                    )
                    continue

                logger.error(
                    f"Model {model_name} failed with non-retryable error on key "
                    f"{masked}: {str(exc)[:120]}"
                )
                raise

        if last_error is not None:
            raise last_error

        raise Exception("No Gemini model available for this API key.")

    @staticmethod
    def _is_retryable(error_str: str) -> bool:
        """Return True if the error is transient and another key may succeed."""
        return any(kw in error_str for kw in _RETRYABLE_KEYWORDS)

    @staticmethod
    def _is_key_error(error_str: str) -> bool:
        """Return True if the error indicates the key is invalid/forbidden."""
        return any(kw in error_str for kw in _KEY_ERROR_KEYWORDS)

    def _call_gemini(self, prompt: str) -> str:
        """Central Gemini API call with automatic key rotation.

        Iterates over every configured API key.  On transient failures
        (rate limits, quota, server errors, invalid/forbidden key) the key is
        placed in cooldown and the next one is tried.  Non-retryable errors
        (bad prompt, etc.) are raised immediately.

        Returns:
            str: Raw response text from Gemini.

        Raises:
            Exception: Descriptive error after all keys are exhausted.
        """
        total = len(self.key_manager.api_keys)
        if total == 0:
            raise Exception(
                "GEMINI_API_KEY environment variable not set. "
                "Please check your .env file."
            )

        tried: set[str] = set()
        last_error: Exception | None = None

        for _ in range(total):
            api_key = self.key_manager.get_next_key()

            if api_key in tried:
                break
            tried.add(api_key)

            key_idx = (
                self.key_manager.api_keys.index(api_key) + 1
                if api_key in self.key_manager.api_keys else '?'
            )
            masked = self._mask_key(api_key)

            if api_key != self.api_key or self.model is None:
                if not self._configure_model(api_key):
                    logger.warning(
                        f"Key {key_idx}/{total} ({masked}): "
                        "no working model found, skipping"
                    )
                    self.key_manager.mark_key_failed(
                        api_key, cooldown_seconds=30, reason='no model'
                    )
                    continue

            try:
                response_text = self._call_gemini_with_model_fallback(api_key, prompt)
                logger.info(f"Gemini call succeeded — key {key_idx}/{total} ({masked})")
                return response_text

            except Exception as exc:
                error_str = str(exc).lower()
                last_error = exc

                if self._is_key_error(error_str):
                    logger.error(
                        f"Key {key_idx}/{total} ({masked}): "
                        f"invalid / forbidden key — {str(exc)[:80]}"
                    )
                    self.key_manager.mark_key_failed(
                        api_key, cooldown_seconds=3600, reason='invalid/forbidden key'
                    )
                    continue

                if self._is_retryable(error_str):
                    cooldown = (
                        120 if any(kw in error_str for kw in ('quota', 'resource_exhausted'))
                        else 60
                    )
                    logger.warning(
                        f"Key {key_idx}/{total} ({masked}): "
                        f"retryable error — {str(exc)[:80]} "
                        f"(cooldown {cooldown}s)"
                    )
                    self.key_manager.mark_key_failed(
                        api_key, cooldown_seconds=cooldown, reason='rate limit / quota'
                    )
                    continue

                logger.error(
                    f"Key {key_idx}/{total} ({masked}): "
                    f"non-retryable error — {str(exc)[:120]}"
                )
                raise

        if last_error is not None:
            error_str = str(last_error)
            lowered = error_str.lower()

            if '429' in lowered or 'quota' in lowered or 'resource_exhausted' in lowered:
                raise Exception(
                    "Gemini quota exceeded for the configured API key(s). "
                    "Please check Google AI Studio billing/quota or add another API key."
                )

            if self._is_key_error(lowered):
                raise Exception(
                    "Gemini API key is invalid or does not have permission to use the configured model."
                )

            raise Exception(f"Gemini request failed: {error_str}")

        raise Exception(
            "All Gemini API keys are temporarily unavailable. "
            "Please try again later."
        )

    @staticmethod
    def _strip_fences(text: str) -> str:
        """Remove markdown code fences from a response string."""
        if text.startswith('```'):
            lines = text.splitlines()
            inner = lines[1:] if lines[0].startswith('```') else lines
            if inner and inner[-1].strip() == '```':
                inner = inner[:-1]
            return '\n'.join(inner).strip()
        return text

    @classmethod
    def _infer_prompt_language(cls, text: str) -> str:
        """Infer prompt language from user input without relying on UI language."""
        normalized = (text or '').strip().lower()
        if not normalized:
            return 'en'

        if cls._VIETNAMESE_CHAR_PATTERN.search(normalized):
            return 'vi'

        tokens = re.findall(r"\b[\w']+\b", normalized)
        vi_hits = sum(1 for token in tokens if token in cls._VIETNAMESE_WORDS)
        en_hits = sum(1 for token in tokens if token in cls._ENGLISH_WORDS)

        if vi_hits > en_hits:
            return 'vi'
        if en_hits > vi_hits:
            return 'en'

        if any(token in {'toi', 'hay', 'tao', 'mot', 'con', 'meo', 'anh', 'sang', 'canh'} for token in tokens):
            return 'vi'

        return 'en'

    def optimize_prompt(
        self,
        original_prompt: str,
        language: str = None,
        style: str = '',
        mood: str = '',
        camera_movement: str = '',
        lighting: str = '',
        aspect_ratio: str = '',
        duration: str = '',
    ) -> dict:
        """Transform a rough video idea into a structured, professional video prompt.

        Args:
            original_prompt: User's raw idea.
            language: Output language code ('en' or 'vi'). Auto-detects if None.
            style: Visual style override (e.g. 'cinematic', 'anime').
            mood: Emotional tone override (e.g. 'dramatic', 'peaceful').
            camera_movement: Camera behavior override (e.g. 'dolly', 'handheld').
            lighting: Lighting setup override (e.g. 'golden_hour', 'neon').
            aspect_ratio: Frame aspect ratio (e.g. '16:9', '9:16').
            duration: Clip duration hint (e.g. '5s', '30s').

        Returns:
            {
                'optimized':        str   – polished paragraph ready for AI video tools,
                'structured_prompt': dict – 10-field structured breakdown,
                'suggestions':      list  – actionable improvement tips,
                'negative_prompt':  str   – comma-separated elements to avoid,
            }
        """
        _default_negative = (
            'blur, distortion, low quality, artifacts, watermark, '
            'inconsistent faces, warped anatomy, duplicate subjects'
        )
        _default_structured = {
            'subject': '',
            'identity': '',
            'action': '',
            'environment': '',
            'camera': '',
            'lighting': '',
            'mood': '',
            'visual_style': '',
            'consistency': '',
            'negative_prompt': _default_negative,
        }

        _style_map = {
            'cinematic':      'cinematic composition with film-like look, shallow depth of field, and professional color grading',
            'documentary':    'documentary visual style, natural and observational with handheld authenticity',
            'anime':          'anime visual style with stylized 2D animation aesthetic',
            'photorealistic': 'hyper-photorealistic style with lifelike detail',
            'stylized':       'stylized artistic look with bold artistic choices',
            'abstract':       'abstract visual aesthetic with non-representational forms',
            'vintage':        'vintage film aesthetic with warm desaturated tones and grain',
            'futuristic':     'futuristic sci-fi visual style with sleek high-tech elements',
            'noir':           'film noir style with high-contrast moody shadows and dark atmosphere',
        }
        _mood_map = {
            'dramatic':     'dramatic mood with intense emotional tension and powerful atmosphere',
            'peaceful':     'calm, peaceful atmosphere with gentle pacing and serene energy',
            'tense':        'tense, suspenseful atmosphere building quiet dread',
            'joyful':       'joyful, uplifting mood full of warmth and positivity',
            'melancholic':  'melancholic, bittersweet emotional tone with reflective sadness',
            'mysterious':   'mysterious, enigmatic atmosphere with an air of intrigue',
            'epic':         'epic grand-scale mood with sweeping emotional intensity',
            'intimate':     'intimate, close and personal emotional tone',
            'surreal':      'surreal dreamlike atmosphere defying ordinary logic',
        }
        _camera_map = {
            'static':   'locked-off static camera with no movement',
            'pan':      'slow, deliberate horizontal pan',
            'tilt':     'smooth vertical tilt revealing the scene',
            'dolly':    'smooth dolly push-in shot drawing the viewer into the scene',
            'tracking': 'tracking shot that follows the subject fluidly',
            'crane':    'sweeping crane or jib shot moving overhead',
            'handheld': 'handheld camera with natural organic sway',
        }
        _lighting_map = {
            'natural':      'natural ambient lighting with soft shadows',
            'golden_hour':  'warm golden-hour lighting with long soft shadows and a golden glow',
            'studio':       'clean professional studio lighting with even exposure',
            'dramatic':     'dramatic high-contrast lighting with deep shadows and strong highlights',
            'soft':         'soft diffused lighting with gentle transitions and flattering fill',
            'neon':         'vivid neon lighting with bold colored light casting',
            'backlit':      'strong backlit silhouette effect with glowing rim light',
        }

        _constraints: list[str] = []
        style_desc = _style_map.get(style, '')
        mood_desc = _mood_map.get(mood, '')
        camera_desc = _camera_map.get(camera_movement, '')
        lighting_desc = _lighting_map.get(lighting, '')

        if style_desc:
            _constraints.append(f"VISUAL STYLE (mandatory): Use {style_desc}.")
        if mood_desc:
            _constraints.append(f"MOOD (mandatory): Convey {mood_desc}.")
        if camera_desc:
            _constraints.append(f"CAMERA MOVEMENT (mandatory): Use a {camera_desc}.")
        if lighting_desc:
            _constraints.append(f"LIGHTING (mandatory): Apply {lighting_desc}.")
        if aspect_ratio:
            _constraints.append(
                f"ASPECT RATIO: The video is formatted for {aspect_ratio}. "
                "Ensure the optimized prompt and composition are suitable for this ratio."
            )
        if duration:
            _secs = duration.replace('s', '')
            try:
                sec_int = int(_secs)
                if sec_int <= 5:
                    pacing = "fast-paced, single focused shot with minimal complexity"
                elif sec_int <= 15:
                    pacing = "moderate pacing with 1–2 camera moves and clear narrative arc"
                else:
                    pacing = "slower deliberate pacing with multiple layered elements and detailed scene work"
            except ValueError:
                pacing = "pacing appropriate for the duration"
            _constraints.append(
                f"DURATION ({duration}): Guide the shot complexity and pacing — {pacing}."
            )

        constraint_block = ''
        if _constraints:
            constraint_block = (
                "\n\nUSER-SELECTED CONSTRAINTS — these are mandatory and override any automatic inference:\n"
                + '\n'.join(f"- {c}" for c in _constraints)
                + "\nYou MUST reflect ALL of the above in both the 'optimized' paragraph and the "
                "matching structured_prompt fields (visual_style, mood, camera, lighting)."
            )

        if language not in {'en', 'vi'}:
            language = self._infer_prompt_language(original_prompt)

        if language == 'en':
            lang_rule = (
                "LANGUAGE RULE: You MUST write ALL output fields entirely in English. "
                "This rule overrides the language of the user's input — even if the user "
                "writes in Vietnamese or any other language, every field in your JSON response "
                "must be in English. This is mandatory."
            )
            lang_match_rule = (
                "- Write ALL fields in English regardless of the user's input language."
            )
        elif language == 'vi':
            lang_rule = (
                "LANGUAGE RULE: You MUST write ALL output fields entirely in Vietnamese (Tiếng Việt). "
                "This rule overrides the language of the user's input — even if the user "
                "writes in English or any other language, every field in your JSON response "
                "must be in Vietnamese. This is mandatory."
            )
            lang_match_rule = (
                "- Write ALL fields in Vietnamese (Tiếng Việt) regardless of the user's input language."
            )
        system_prompt = f"""You are an AI prompt engineer for video models.
Turn the user's idea into one professional JSON response for AI video generation.

{lang_rule}

Return ONLY valid JSON with these keys:
{{
  "optimized": "one polished paragraph for an AI video tool",
  "structured_prompt": {{
    "subject": "main subject",
    "identity": "appearance details",
    "action": "what happens",
    "environment": "scene and background",
    "camera": "shot type and movement",
    "lighting": "lighting setup",
    "mood": "tone and atmosphere",
    "visual_style": "visual style",
    "consistency": "keep character details consistent across frames",
    "negative_prompt": "comma-separated things to avoid"
  }},
  "suggestions": ["tip 1", "tip 2", "tip 3"],
  "negative_prompt": "same as structured_prompt.negative_prompt"
}}

Rules:
- optimized must be one rich natural paragraph, roughly 260 to 320 words.
{lang_match_rule}
- Never leave fields empty; use sensible defaults.
- Keep structured_prompt values short but useful.
- No markdown, no explanations outside JSON.
{constraint_block}

User idea:"""

        full_prompt = f"{system_prompt}\n\n{original_prompt}"

        try:
            response_text = self._call_gemini(full_prompt)
        except Exception as exc:
            msg = str(exc)
            if 'all gemini api keys' in msg.lower():
                raise Exception(msg)
            logger.error(f"optimize_prompt failed: {msg}")
            logger.error(f"Prompt (first 100 chars): {original_prompt[:100]}")
            raise Exception(f"Gemini API error: {msg}")

        response_text = self._strip_fences(response_text.strip())

        try:
            result = json.loads(response_text)
        except json.JSONDecodeError as exc:
            logger.warning(f"JSON parse failed, using fallback: {exc}")
            return {
                'optimized': response_text,
                'structured_prompt': _default_structured.copy(),
                'suggestions': ['Review and refine the prompt manually for best results'],
                'negative_prompt': _default_negative,
            }

        if not result.get('optimized'):
            result['optimized'] = original_prompt

        if not isinstance(result.get('structured_prompt'), dict):
            result['structured_prompt'] = _default_structured.copy()
        else:
            for key, default_val in _default_structured.items():
                result['structured_prompt'].setdefault(key, default_val)

        if not isinstance(result.get('suggestions'), list):
            result['suggestions'] = []

        if not result.get('negative_prompt'):
            result['negative_prompt'] = (
                result['structured_prompt'].get('negative_prompt') or _default_negative
            )

        logger.info(f"Prompt optimized successfully: {original_prompt[:50]}…")
        return result

    def get_prompt_suggestions(self, prompt_type: str = 'general') -> dict:
        """Return static structured tips for different video prompt types."""
        suggestions = {
            'cinematic': {
                'tips': [
                    'Specify camera movement (dolly, pan, tilt, crane shot)',
                    'Include lighting style (golden hour, dramatic shadows, soft diffused)',
                    'Add film-like qualities (shallow depth of field, bokeh, lens flare)',
                    'Describe the mood and atmosphere (suspenseful, dreamy, energetic)',
                    'Mention shot type (close-up, wide shot, establishing shot, POV)',
                ],
                'example': (
                    'Wide establishing shot, golden hour lighting, a lone figure walking through '
                    'misty mountains, cinematic depth of field, warm color grading, 24fps film '
                    'look, slight camera drift forward'
                ),
                'negative_prompt': 'blur, shaky footage, overexposed, underexposed, distortion, artifacts',
            },
            'tutorial': {
                'tips': [
                    'Use stable, straightforward camera angles',
                    'Ensure good visibility of the subject or process',
                    'Keep movements smooth and purposeful',
                    'Use clear, even lighting',
                    'Focus on the main action or demonstration',
                ],
                'example': (
                    'Medium shot, even studio lighting, hands demonstrating craft technique on '
                    'wooden table, clean background, stable camera, clear focus on the work area'
                ),
                'negative_prompt': 'blur, fast motion, dark shadows, cluttered background, shaky camera',
            },
            'product_demo': {
                'tips': [
                    'Highlight product features with close-ups',
                    'Use rotating or orbiting camera movements',
                    'Apply clean, professional lighting',
                    'Include lifestyle context or usage scenarios',
                    'Show scale and proportions clearly',
                ],
                'example': (
                    'Smooth 360-degree orbit around product on white seamless background, soft key '
                    'light with subtle rim lighting, shallow depth of field, product in sharp focus, '
                    'professional commercial look'
                ),
                'negative_prompt': 'blur, poor lighting, cluttered background, unflattering angles, distortion',
            },
            'general': {
                'tips': [
                    'Be specific about what you want to see',
                    'Include details about setting, lighting, and mood',
                    'Specify camera angles and movement if important',
                    'Describe the action or story unfolding',
                    'Add style references if you have a particular look in mind',
                ],
                'example': (
                    'A vibrant street market at sunset, camera slowly panning across colorful '
                    'stalls, warm golden light, people browsing goods, authentic documentary style'
                ),
                'negative_prompt': 'blur, distortion, low quality, artifacts, unrealistic motion',
            },
        }
        return suggestions.get(prompt_type.lower(), suggestions['general'])

    def analyze_prompt(self, prompt: str) -> dict:
        """Analyze a prompt and return structured feedback.

        Args:
            prompt: The prompt text to analyze.

        Returns:
            Dictionary containing scores and feedback fields.
        """
        instruction = f"""Analyze the following video generation prompt and provide feedback:

Prompt to analyze: "{prompt}"

Provide your analysis in JSON format with these keys:
{{
  "clarity_score": <number 1-10>,
  "specificity_score": <number 1-10>,
  "effectiveness_score": <number 1-10>,
  "strengths": ["strength 1", "strength 2"],
  "improvements": ["improvement 1", "improvement 2"],
  "missing_elements": ["missing element 1", "missing element 2"]
}}"""

        try:
            response_text = self._call_gemini(instruction)
        except Exception as exc:
            raise Exception(f"Failed to analyze prompt: {exc}")

        response_text = self._strip_fences(response_text.strip())

        try:
            result = json.loads(response_text)
            result['prompt'] = prompt
            return result
        except json.JSONDecodeError:
            logger.warning("Failed to parse analysis JSON response")
            return {
                'prompt': prompt,
                'analysis': response_text,
                'clarity_score': 5,
                'specificity_score': 5,
                'effectiveness_score': 5,
            }
