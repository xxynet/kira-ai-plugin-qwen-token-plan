"""Alibaba Cloud Bailian Token Plan (Qwen Token Plan) provider.

Token Plan uses its own domain and its own ``sk-sp-`` API keys, so it cannot
share the built-in Aliyun Bailian provider, which derives DashScope endpoints
from a different base URL.

Text models speak the OpenAI-compatible protocol under
``{origin}/compatible-mode/v1``; image, video, TTS, STT and decision models
use the DashScope-native protocol under ``{origin}/api/v1``.

Model lists are fetched from the OpenAI-compatible ``GET /models`` endpoint.
Because that endpoint returns models of every capability in one list, entries
are classified by capability; a static catalog is only used when the remote
listing fails.
"""

import asyncio
import base64
import json
import logging
import math
import time
from typing import Literal

import httpx
from openai import AsyncOpenAI

from core.chat.message_elements import Image, Record, Video
from core.provider import (
    BaseProvider,
    ChoiceResponse,
    DecisionContent,
    DecisionModelClient,
    ImageModelClient,
    ModelInfo,
    ModelMetadata,
    ModelType,
    NoulResponse,
    ProviderAPIError,
    RemoteModelInfo,
    ScoreResponse,
    STTModelClient,
    TTSModelClient,
    VideoModelClient,
)
from core.provider.model_sources import models_dev_client
from core.provider.openai_compatible import (
    OpenAICompatibleLLMClient,
    build_llm_default_headers,
)

logger = logging.getLogger(__name__)

# Token Plan endpoint origins (the OpenAI-compatible path is appended to these).
_REGION_ORIGIN = {
    "beijing": "https://token-plan.cn-beijing.maas.aliyuncs.com",
    "singapore": "https://token-plan.ap-southeast-1.maas.aliyuncs.com",
}
_COMPATIBLE_SUFFIX = "/compatible-mode/v1"

_IMAGE_GENERATION_PATH = "/api/v1/services/aigc/multimodal-generation/generation"
_VIDEO_SYNTHESIS_PATH = "/api/v1/services/aigc/video-generation/video-synthesis"
_TASK_PATH = "/api/v1/tasks/{task_id}"
_TTS_PATH = "/api/v1/services/audio/tts/SpeechSynthesizer"
_ASR_PATH = "/api/v1/services/aigc/multimodal-generation/generation"

_AUDIO_MIME = {
    "mp3": "audio/mpeg",
    "wav": "audio/wav",
    "pcm": "audio/pcm",
    "opus": "audio/opus",
}

_MIME_TO_AUDIO_FORMAT = {
    "audio/mpeg": "mp3",
    "audio/mp3": "mp3",
    "audio/wav": "wav",
    "audio/x-wav": "wav",
    "audio/wave": "wav",
    "audio/pcm": "pcm",
    "audio/ogg": "opus",
    "audio/opus": "opus",
    "audio/aac": "aac",
    "audio/amr": "amr",
}

# Fallback catalog used only when the remote GET /models request fails, plus
# display metadata for remote entries (the remote payload may omit names).
_LLM_CATALOG = [
    {
        "id": "auto",
        "name": "Auto",
        "description": "Smart routing across Token Plan models (cannot use tool_choice)",
    },
    {
        "id": "qwen4-max",
        "name": "Qwen4 Max",
        "description": "Flagship reasoning, vision and text generation",
    },
    {
        "id": "qwen3.8-max",
        "name": "Qwen3.8 Max",
        "description": "Reasoning, vision and text generation",
    },
    {
        "id": "qwen3.8-flash",
        "name": "Qwen3.8 Flash",
        "description": "Fast reasoning, vision and text generation",
    },
    {
        "id": "qwen3.7-max",
        "name": "Qwen3.7 Max",
        "description": "Reasoning and text generation",
    },
    {
        "id": "qwen3.7-plus",
        "name": "Qwen3.7 Plus",
        "description": "Reasoning, vision and text generation",
    },
    {
        "id": "qwen3.6-flash",
        "name": "Qwen3.6 Flash",
        "description": "Fast reasoning, vision and text generation",
    },
    {
        "id": "deepseek-v4.1-flash",
        "name": "DeepSeek V4.1 Flash",
        "description": "Reasoning, vision and text generation",
    },
    {
        "id": "deepseek-v4.1-flash-1017",
        "name": "DeepSeek V4.1 Flash 1017",
        "description": "Reasoning, vision and text generation (snapshot)",
    },
    {
        "id": "deepseek-v4-pro",
        "name": "DeepSeek V4 Pro",
        "description": "Reasoning and text generation",
    },
    {
        "id": "deepseek-v4-pro-0813",
        "name": "DeepSeek V4 Pro 0813",
        "description": "Reasoning and text generation (snapshot)",
    },
    {
        "id": "deepseek-v4-flash-0731",
        "name": "DeepSeek V4 Flash 0731",
        "description": "Reasoning and text generation (snapshot)",
    },
    {
        "id": "glm-5.3",
        "name": "GLM 5.3",
        "description": "Reasoning and text generation",
    },
    {
        "id": "glm-5.2",
        "name": "GLM 5.2",
        "description": "Reasoning and text generation",
    },
]

_IMAGE_CATALOG = [
    {
        "id": "qwen-image-3.0-pro",
        "name": "Qwen Image 3.0 Pro",
        "description": "Image generation and editing with negative prompt support",
    },
    {
        "id": "wan2.7-image",
        "name": "Wan 2.7 Image",
        "description": "Image generation and editing with reference images",
    },
    {
        "id": "wan2.7-image-pro",
        "name": "Wan 2.7 Image Pro",
        "description": "Higher-fidelity image generation and editing",
    },
]

_VIDEO_CATALOG = [
    {
        "id": "wan3.0-video",
        "name": "Wan 3.0 Video",
        "description": "Text, first-frame and reference image to video",
    },
    {
        "id": "happyhorse-1.1-t2v",
        "name": "HappyHorse 1.1 T2V",
        "description": "Text-to-video with selectable aspect ratio",
    },
    {
        "id": "happyhorse-1.1-i2v",
        "name": "HappyHorse 1.1 I2V",
        "description": "Image-to-video driven by one first-frame image",
    },
    {
        "id": "happyhorse-1.1-r2v",
        "name": "HappyHorse 1.1 R2V",
        "description": "Reference-to-video with up to 9 reference images",
    },
]

_TTS_CATALOG = [
    {
        "id": "qwen-audio-3.0-tts-plus",
        "name": "Qwen Audio 3.0 TTS Plus",
        "description": "Speech synthesis with system or cloned voices",
    },
]

_STT_CATALOG = [
    {
        "id": "qwen-audio-3.0-asr-flash",
        "name": "Qwen Audio 3.0 ASR Flash",
        "description": "Speech recognition for audio up to 5 minutes",
    },
]

_DECISION_CATALOG = [
    {
        "id": "decision-model-preview",
        "name": "Decision Model Preview",
        "description": "Structured yes/no, choice and score decisions",
    },
]

_MODEL_CATALOGS = {
    ModelType.LLM.value: _LLM_CATALOG,
    ModelType.IMAGE.value: _IMAGE_CATALOG,
    ModelType.VIDEO.value: _VIDEO_CATALOG,
    ModelType.TTS.value: _TTS_CATALOG,
    ModelType.STT.value: _STT_CATALOG,
    ModelType.DECISION.value: _DECISION_CATALOG,
}

_MODEL_TYPE_BY_ID = {
    item["id"]: model_type
    for model_type, catalog in _MODEL_CATALOGS.items()
    for item in catalog
}

_MODEL_INFO_BY_ID = {
    item["id"]: item for catalog in _MODEL_CATALOGS.values() for item in catalog
}

_MODEL_LIST_TIMEOUT = 10.0
_MODEL_LIST_CACHE_TTL = 300.0


def classify_model_id(model_id: str) -> str | None:
    """Map a remote model id to a KiraAI capability, or None if unsupported."""
    known = _MODEL_TYPE_BY_ID.get(model_id)
    if known:
        return known

    lowered = model_id.lower()
    if "realtime" in lowered:
        return None
    if "tts" in lowered:
        return ModelType.TTS.value
    if "asr" in lowered or "stt" in lowered:
        return ModelType.STT.value
    if "decision" in lowered:
        return ModelType.DECISION.value
    if "image" in lowered:
        return ModelType.IMAGE.value
    if "video" in lowered or lowered.endswith(("-t2v", "-i2v", "-r2v")):
        return ModelType.VIDEO.value
    return ModelType.LLM.value


def resolve_origin(provider_config: dict) -> str:
    """Return the Token Plan API origin, honoring an explicit base URL override."""
    config = provider_config or {}
    custom = str(config.get("base_url") or "").strip().rstrip("/")
    if custom:
        if custom.endswith(_COMPATIBLE_SUFFIX):
            return custom[: -len(_COMPATIBLE_SUFFIX)]
        return custom
    region = str(config.get("region") or "beijing").strip().lower()
    return _REGION_ORIGIN.get(region, _REGION_ORIGIN["beijing"])


def resolve_base_url(provider_config: dict) -> str:
    """Resolve the OpenAI-compatible endpoint, honoring an explicit override."""
    config = provider_config or {}
    custom = str(config.get("base_url") or "").strip()
    if custom:
        return custom.rstrip("/")
    return resolve_origin(config) + _COMPATIBLE_SUFFIX


async def _request_json(
    client: httpx.AsyncClient | None,
    provider_config: dict,
    method: str,
    url: str,
    *,
    timeout: float,
    body: dict | None = None,
    extra_headers: dict | None = None,
) -> dict:
    """Send one bounded request without exposing credentials or content in errors."""
    api_key = str((provider_config or {}).get("api_key") or "").strip()
    if not api_key:
        raise ProviderAPIError("Token Plan API key is not configured")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Token Plan timeout must be a positive finite number")

    headers = build_llm_default_headers(provider_config)
    headers["Authorization"] = f"Bearer {api_key}"
    if extra_headers:
        headers.update(extra_headers)
    content = None
    if body is not None:
        try:
            content = json.dumps(body, ensure_ascii=False, allow_nan=False).encode(
                "utf-8"
            )
        except (TypeError, ValueError, RecursionError):
            raise ValueError(
                "Token Plan request must contain finite JSON values"
            ) from None
        headers["Content-Type"] = "application/json"

    try:
        if client is None:
            raise RuntimeError("Token Plan client is not initialized")
        response = await asyncio.wait_for(
            client.request(
                method, url, headers=headers, content=content, timeout=timeout
            ),
            timeout=timeout,
        )
        response.raise_for_status()
        data = response.json()
    except httpx.HTTPStatusError as exc:
        raise ProviderAPIError(
            f"Token Plan API returned HTTP {exc.response.status_code}"
        ) from None
    except (asyncio.TimeoutError, httpx.TimeoutException):
        raise ProviderAPIError("Token Plan API request timed out") from None
    except httpx.RequestError:
        raise ProviderAPIError("Token Plan API connection failed") from None
    except httpx.InvalidURL:
        raise ProviderAPIError("Token Plan API URL is invalid") from None
    except ValueError:
        raise ProviderAPIError("Token Plan API returned invalid JSON") from None
    if not isinstance(data, dict):
        raise ProviderAPIError("Token Plan API returned an unexpected response")
    return data


async def _download(
    client: httpx.AsyncClient | None, url: str, *, timeout: float
) -> bytes:
    try:
        if client is None:
            raise RuntimeError("Token Plan client is not initialized")
        response = await asyncio.wait_for(
            client.get(url, timeout=timeout), timeout=timeout
        )
        response.raise_for_status()
        return response.content
    except httpx.HTTPStatusError as exc:
        raise ProviderAPIError(
            f"Token Plan media download returned HTTP {exc.response.status_code}"
        ) from None
    except (asyncio.TimeoutError, httpx.TimeoutException):
        raise ProviderAPIError("Token Plan media download timed out") from None
    except httpx.RequestError:
        raise ProviderAPIError("Token Plan media download failed") from None


class QwenTokenPlanLLMClient(OpenAICompatibleLLMClient):
    def _build_client(self) -> AsyncOpenAI:
        provider_config = self.model.provider_config or {}
        return AsyncOpenAI(
            api_key=provider_config.get("api_key", ""),
            base_url=resolve_base_url(provider_config),
            default_headers=build_llm_default_headers(provider_config),
        )

    def _build_request_kwargs(self, request, **overrides) -> dict:
        kwargs = super()._build_request_kwargs(request, **overrides)
        # The `auto` model rejects the tool_choice parameter.
        if (self.model.model_name or "").strip().lower() == "auto":
            kwargs.pop("tool_choice", None)
        return kwargs


class QwenTokenPlanImageClient(ImageModelClient):
    def __init__(self, model: ModelInfo) -> None:
        super().__init__(model)
        self.client: httpx.AsyncClient | None = None

    async def initialize(self) -> None:
        if self.client is None:
            self.client = httpx.AsyncClient(follow_redirects=True)

    async def terminate(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    async def text_to_image(self, prompt: str) -> Image:
        return await self._generate(prompt, [])

    async def image_to_image(self, prompt: str, image: Image | list[Image]) -> Image:
        refs = image if isinstance(image, list) else [image]
        refs = [ref for ref in refs if ref is not None]
        if not refs:
            raise ValueError("Token Plan image editing requires a reference image")
        return await self._generate(prompt, refs)

    async def _generate(self, prompt: str, refs: list[Image]) -> Image:
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ValueError("Token Plan image generation requires a prompt")

        model_config = self.model.model_config or {}
        content: list[dict] = [{"image": await ref.to_data_url()} for ref in refs]
        content.append({"text": prompt})

        parameters: dict = {}
        size = str(model_config.get("size") or "").strip()
        if size and size.lower() != "auto":
            # DashScope sizes use '*' as the separator; accept '1024x1024' too.
            parameters["size"] = size.replace("x", "*").replace("X", "*")
        negative_prompt = str(model_config.get("negative_prompt") or "").strip()
        if negative_prompt:
            parameters["negative_prompt"] = negative_prompt
        if model_config.get("prompt_extend") is not None:
            parameters["prompt_extend"] = bool(model_config["prompt_extend"])
        if model_config.get("watermark") is not None:
            parameters["watermark"] = bool(model_config["watermark"])
        if model_config.get("seed") is not None:
            parameters["seed"] = int(model_config["seed"])

        body = {
            "model": self.model.model_name,
            "input": {"messages": [{"role": "user", "content": content}]},
        }
        if parameters:
            body["parameters"] = parameters

        data = await _request_json(
            self.client,
            self.model.provider_config,
            "POST",
            resolve_origin(self.model.provider_config) + _IMAGE_GENERATION_PATH,
            timeout=float(model_config.get("timeout", 120)),
            body=body,
        )
        return Image(image=self._extract_image_url(data))

    @staticmethod
    def _extract_image_url(data: dict) -> str:
        output = data.get("output")
        choices = output.get("choices") if isinstance(output, dict) else None
        for choice in choices or []:
            message = choice.get("message") if isinstance(choice, dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            for part in content or []:
                if isinstance(part, dict) and part.get("image"):
                    return str(part["image"])
        raise ProviderAPIError("Token Plan image API returned no image")


class QwenTokenPlanVideoClient(VideoModelClient):
    def __init__(self, model: ModelInfo) -> None:
        super().__init__(model)
        self.client: httpx.AsyncClient | None = None

    async def initialize(self) -> None:
        if self.client is None:
            self.client = httpx.AsyncClient(follow_redirects=True)

    async def terminate(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    async def generate_video(
        self, prompt: str, ref: list[Image] | None = None, duration: int = 5, **kwargs
    ) -> Video:
        model_config = self.model.model_config or {}
        provider_config = self.model.provider_config or {}
        model_name = (self.model.model_name or "").strip()
        model_lower = model_name.lower()
        refs = [image for image in (ref or []) if image is not None]

        media: list[dict] = []
        if "r2v" in model_lower:
            if not 1 <= len(refs) <= 9:
                raise ValueError(
                    "Token Plan reference-to-video requires 1 to 9 reference images"
                )
            media = [
                {"type": "reference_image", "url": await image.to_data_url()}
                for image in refs
            ]
        elif "i2v" in model_lower:
            if len(refs) != 1:
                raise ValueError(
                    "Token Plan image-to-video requires exactly one first-frame image"
                )
            media = [{"type": "first_frame", "url": await refs[0].to_data_url()}]
        elif "t2v" in model_lower:
            if refs:
                raise ValueError(
                    "Token Plan text-to-video does not accept reference images"
                )
        elif refs:
            # wan3.0-video decides its mode from the supplied media: one image
            # anchors the first frame, several images act as references.
            if len(refs) > 10:
                raise ValueError(
                    "Token Plan video generation accepts at most 10 reference images"
                )
            media_type = "first_frame" if len(refs) == 1 else "reference_image"
            media = [
                {"type": media_type, "url": await image.to_data_url()} for image in refs
            ]

        input_body: dict = {}
        if str(prompt or "").strip():
            input_body["prompt"] = prompt
        if media:
            input_body["media"] = media

        parameters: dict = {}
        resolution = str(model_config.get("resolution") or "").strip().upper()
        if resolution:
            parameters["resolution"] = resolution
        ratio = str(model_config.get("ratio") or "").strip()
        # Image-to-video follows the first frame's aspect ratio, so ratio is
        # not accepted by HappyHorse I2V.
        if ratio and "i2v" not in model_lower:
            parameters["ratio"] = ratio
        video_duration = model_config.get("duration")
        parameters["duration"] = int(video_duration or duration or 5)
        if model_config.get("watermark") is not None:
            parameters["watermark"] = bool(model_config["watermark"])
        if model_config.get("seed") is not None:
            parameters["seed"] = int(model_config["seed"])

        body = {"model": model_name, "input": input_body, "parameters": parameters}
        origin = resolve_origin(provider_config)
        task = await _request_json(
            self.client,
            provider_config,
            "POST",
            origin + _VIDEO_SYNTHESIS_PATH,
            timeout=60,
            body=body,
            extra_headers={"X-DashScope-Async": "enable"},
        )
        output = task.get("output")
        task_id = output.get("task_id") if isinstance(output, dict) else None
        if not task_id:
            code = task.get("code") or "unknown error"
            raise ProviderAPIError(f"Token Plan video API rejected the task: {code}")

        poll_timeout = float(model_config.get("timeout", 900))
        deadline = time.monotonic() + poll_timeout
        while time.monotonic() < deadline:
            await asyncio.sleep(5)
            status_data = await _request_json(
                self.client,
                provider_config,
                "GET",
                origin + _TASK_PATH.format(task_id=task_id),
                timeout=30,
            )
            status_output = status_data.get("output")
            if not isinstance(status_output, dict):
                raise ProviderAPIError(
                    "Token Plan video API returned an invalid task response"
                )
            status = str(status_output.get("task_status") or "").upper()
            if status == "SUCCEEDED":
                video_url = status_output.get("video_url")
                if not video_url:
                    raise ProviderAPIError(
                        "Token Plan video task succeeded without a video URL"
                    )
                return Video(file=str(video_url), mime="video/mp4")
            if status in ("FAILED", "CANCELED", "UNKNOWN"):
                raise ProviderAPIError(
                    f"Token Plan video task ended with status {status}"
                )
        raise ProviderAPIError("Token Plan video task timed out")


class QwenTokenPlanTTSClient(TTSModelClient):
    def __init__(self, model: ModelInfo) -> None:
        super().__init__(model)
        self.client: httpx.AsyncClient | None = None

    async def initialize(self) -> None:
        if self.client is None:
            self.client = httpx.AsyncClient(follow_redirects=True)

    async def terminate(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    async def text_to_speech(self, text: str, **kwargs) -> Record:
        text = str(text or "").strip()
        if not text:
            raise ValueError("Token Plan TTS requires non-empty text")

        model_config = self.model.model_config or {}
        voice = str(model_config.get("voice") or "").strip()
        if not voice:
            raise ValueError("Token Plan TTS requires a voice ID")

        audio_format = str(model_config.get("audio_format") or "mp3").strip().lower()
        input_body = {"text": text, "voice": voice, "format": audio_format}
        sample_rate = model_config.get("sample_rate")
        if sample_rate:
            input_body["sample_rate"] = int(sample_rate)

        timeout = float(model_config.get("timeout", 60))
        data = await _request_json(
            self.client,
            self.model.provider_config,
            "POST",
            resolve_origin(self.model.provider_config) + _TTS_PATH,
            timeout=timeout,
            body={"model": self.model.model_name, "input": input_body},
        )
        output = data.get("output")
        audio = output.get("audio") if isinstance(output, dict) else None

        url = None
        encoded = None
        if isinstance(audio, dict):
            url = audio.get("url")
            encoded = audio.get("data")
        elif isinstance(audio, str):
            url = audio

        if url:
            audio_bytes = await _download(self.client, str(url), timeout=timeout)
        elif encoded:
            audio_bytes = base64.b64decode(str(encoded))
        else:
            raise ProviderAPIError("Token Plan TTS returned no audio")

        return Record(
            record=base64.b64encode(audio_bytes).decode("ascii"),
            mime=_AUDIO_MIME.get(audio_format, "audio/mpeg"),
        )


class QwenTokenPlanSTTClient(STTModelClient):
    def __init__(self, model: ModelInfo) -> None:
        super().__init__(model)
        self.client: httpx.AsyncClient | None = None

    async def initialize(self) -> None:
        if self.client is None:
            self.client = httpx.AsyncClient(follow_redirects=True)

    async def terminate(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    async def speech_to_text(self, record: Record, **kwargs) -> str:
        if record is None:
            return ""

        model_config = self.model.model_config or {}
        data_url = await record.to_data_url()

        parameters: dict = {}
        audio_format = str(model_config.get("audio_format") or "").strip().lower()
        if not audio_format and record.mime:
            audio_format = _MIME_TO_AUDIO_FORMAT.get(
                str(record.mime).split(";")[0].strip().lower(), ""
            )
        if audio_format:
            parameters["format"] = audio_format
        sample_rate = model_config.get("sample_rate")
        if sample_rate:
            parameters["sample_rate"] = int(sample_rate)
        language_hints = model_config.get("language_hints")
        if isinstance(language_hints, str):
            language_hints = [
                part.strip() for part in language_hints.split(",") if part.strip()
            ]
        if language_hints:
            parameters["language_hints"] = list(language_hints)

        body = {
            "model": self.model.model_name,
            "input": {
                "messages": [
                    {
                        "role": "user",
                        "content": [
                            {"type": "input_audio", "input_audio": {"data": data_url}}
                        ],
                    }
                ]
            },
        }
        if parameters:
            body["parameters"] = parameters

        data = await _request_json(
            self.client,
            self.model.provider_config,
            "POST",
            resolve_origin(self.model.provider_config) + _ASR_PATH,
            timeout=float(model_config.get("timeout", 120)),
            body=body,
        )
        output = data.get("output")
        if not isinstance(output, dict):
            raise ProviderAPIError("Token Plan ASR returned an unexpected response")

        text = output.get("text")
        if text is not None:
            return str(text)

        # Older multimodal responses wrap the transcript in choices.
        for choice in output.get("choices") or []:
            message = choice.get("message") if isinstance(choice, dict) else None
            content = message.get("content") if isinstance(message, dict) else None
            for part in content or []:
                if isinstance(part, dict) and part.get("text"):
                    return str(part["text"])
        raise ProviderAPIError("Token Plan ASR returned no text")


class QwenTokenPlanDecisionClient(DecisionModelClient):
    def __init__(self, model: ModelInfo) -> None:
        super().__init__(model)
        self.client: httpx.AsyncClient | None = None

    async def initialize(self) -> None:
        if self.client is None:
            self.client = httpx.AsyncClient(follow_redirects=True)

    async def terminate(self) -> None:
        if self.client is not None:
            await self.client.aclose()
            self.client = None

    async def noul(
        self,
        state: DecisionContent,
        instructions: DecisionContent | None = None,
        *,
        criteria: dict[Literal["true", "false"], DecisionContent | None] | None = None,
    ) -> NoulResponse:
        if instructions is None and not any(
            value is not None for value in (criteria or {}).values()
        ):
            raise ValueError(
                "Noul requires instructions or a true/false criterion description"
            )
        return await self._request(
            state,
            {"type": "noul", "instructions": instructions, "criteria": criteria},
            NoulResponse,
        )

    async def choice(
        self,
        state: DecisionContent,
        instructions: DecisionContent | None = None,
        *,
        criteria: dict[str, DecisionContent | None],
    ) -> ChoiceResponse:
        if not criteria:
            raise ValueError("Choice requires at least one criterion")
        result = await self._request(
            state,
            {"type": "choice", "instructions": instructions, "criteria": criteria},
            ChoiceResponse,
        )
        if (
            result.choice not in criteria
            or result.probabilities.keys() != criteria.keys()
        ):
            raise ProviderAPIError(
                "Token Plan decision API returned mismatched choices"
            )
        return result

    async def score(
        self,
        state: DecisionContent,
        instructions: DecisionContent | None = None,
        *,
        criteria: list[DecisionContent],
    ) -> ScoreResponse:
        if not 2 <= len(criteria) <= 10:
            raise ValueError("Score requires 2 to 10 criteria levels")
        result = await self._request(
            state,
            {"type": "score", "instructions": instructions, "criteria": criteria},
            ScoreResponse,
        )
        levels = {str(index) for index in range(len(criteria))}
        if (
            result.score > len(criteria) - 1
            or result.probabilities.keys() != levels
            or result.legend.keys() != levels
        ):
            raise ProviderAPIError(
                "Token Plan decision API returned mismatched score levels"
            )
        return result

    async def _request(
        self,
        state: DecisionContent,
        question: dict,
        response_type: type[NoulResponse] | type[ChoiceResponse] | type[ScoreResponse],
    ):
        model_config = self.model.model_config or {}
        body = {
            "model": self.model.model_name,
            "state": state,
            "questions": {
                "decision": {
                    key: value for key, value in question.items() if value is not None
                }
            },
        }
        data = await _request_json(
            self.client,
            self.model.provider_config,
            "POST",
            resolve_base_url(self.model.provider_config) + "/systemone",
            timeout=float(model_config.get("timeout", 30)),
            body=body,
        )
        try:
            answers = data.get("answers")
            if not isinstance(answers, dict) or set(answers) != {"decision"}:
                raise ValueError("Mismatched questions")
            answer = answers["decision"]
            if not isinstance(answer, dict):
                raise ValueError("Invalid answer")
            usage = data.get("usage")
            if not isinstance(usage, dict):
                raise ValueError("Invalid usage")
            # Token Plan decision responses only report input_tokens.
            result = response_type.model_validate(
                {
                    **answer,
                    "model": data["model"],
                    "usage": {
                        "input_tokens": usage.get("input_tokens", 0),
                        "output_tokens": usage.get("output_tokens", 0),
                    },
                }
            )
            if isinstance(result, (ChoiceResponse, ScoreResponse)):
                # Upstream rounds each probability to 2 decimals, so the sum can
                # drift by up to 0.005 per entry.
                tolerance = max(0.01, 0.005 * len(result.probabilities) + 1e-9)
                if not math.isclose(
                    sum(result.probabilities.values()), 1, abs_tol=tolerance
                ):
                    raise ValueError("Invalid probability distribution")
        except (KeyError, TypeError, ValueError):
            raise ProviderAPIError(
                "Token Plan decision API returned an invalid decision response"
            ) from None
        return result


class QwenTokenPlanProvider(BaseProvider):
    models = {
        ModelType.LLM: QwenTokenPlanLLMClient,
        ModelType.IMAGE: QwenTokenPlanImageClient,
        ModelType.VIDEO: QwenTokenPlanVideoClient,
        ModelType.TTS: QwenTokenPlanTTSClient,
        ModelType.STT: QwenTokenPlanSTTClient,
        ModelType.DECISION: QwenTokenPlanDecisionClient,
    }

    def __init__(self, provider_id, provider_name, provider_config) -> None:
        super().__init__(provider_id, provider_name, provider_config)
        self._model_list_cache: tuple[float, list[dict]] | None = None

    async def _fetch_remote_models(self) -> list[dict]:
        """List models from the OpenAI-compatible endpoint, cached for a while."""
        now = time.monotonic()
        if (
            self._model_list_cache is not None
            and now - self._model_list_cache[0] < _MODEL_LIST_CACHE_TTL
        ):
            return self._model_list_cache[1]

        url = resolve_base_url(self.provider_config) + "/models"
        async with httpx.AsyncClient(follow_redirects=True) as client:
            data = await _request_json(
                client, self.provider_config, "GET", url, timeout=_MODEL_LIST_TIMEOUT
            )
        items = data.get("data")
        if not isinstance(items, list):
            raise ProviderAPIError("Token Plan model list is malformed")

        models: list[dict] = []
        for item in items:
            if not isinstance(item, dict):
                continue
            model_id = str(item.get("id") or "").strip()
            if not model_id:
                continue
            info = _MODEL_INFO_BY_ID.get(model_id, {})
            models.append(
                {
                    "id": model_id,
                    "metadata": item.get("metadata"),
                    "name": item.get("name") or info.get("name") or model_id,
                    "description": item.get("description")
                    or info.get("description")
                    or "",
                }
            )
        self._model_list_cache = (now, models)
        return models

    async def get_model_list(self, model_type: ModelType) -> list[RemoteModelInfo]:
        if model_type not in self.models:
            return []
        try:
            remote = await self._fetch_remote_models()
        except ProviderAPIError:
            logger.warning("Token Plan catalog request failed", exc_info=True)
            remote = []

        matching = [
            item for item in remote if classify_model_id(item["id"]) == model_type.value
        ]
        models = []
        for item in matching or _MODEL_CATALOGS.get(model_type.value, []):
            metadata = ModelMetadata()
            if isinstance(item.get("metadata"), dict):
                try:
                    metadata = ModelMetadata.from_dict(item["metadata"])
                except ValueError:
                    logger.warning("Invalid metadata for %s", item["id"], exc_info=True)
            models.append(
                RemoteModelInfo(
                    id=item["id"],
                    name=item.get("name"),
                    description=item.get("description"),
                    model_type=model_type,
                    metadata=metadata,
                )
            )

        catalog = {
            _REGION_ORIGIN["beijing"]: "alibaba-cn",
            _REGION_ORIGIN["singapore"]: "alibaba",
        }.get(resolve_origin(self.provider_config))
        return await models_dev_client.enrich_models(
            models, base_url=resolve_base_url(self.provider_config), provider_id=catalog
        )
