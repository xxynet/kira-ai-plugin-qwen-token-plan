# Qwen Token Plan Provider

English | [简体中文](README.md)

A [KiraAI](https://github.com/KiraAI-Dev/KiraAI) plugin that registers the Alibaba Cloud Bailian **Token Plan** (Qwen Token Plan) provider under the format name `QwenTokenPlan`.

- Plugin version: `1.0.0`
- Requires KiraAI: `>= 3.4.0`
- Provider format: `QwenTokenPlan`

## Supported model clients

| Capability | Supported | Notes |
| --- | --- | --- |
| LLM (chat) | Yes | Non-streaming and streaming chat, function calling, `reasoning_content`, and vision through standard OpenAI-compatible multimodal messages |
| Image | Yes | Text-to-image and image editing through the native multimodal endpoint; size, negative prompt, prompt rewrite, watermark and seed |
| Video | Yes | Text-to-video, first-frame image-to-video and reference-to-video through the async task API; resolution, ratio, duration, watermark and seed |
| TTS | Yes | Speech synthesis with a system or cloned voice; mp3/wav/pcm/opus output |
| STT | Yes | Speech recognition for audio up to 5 minutes |
| Decision | Yes | Yes/no, multi-choice and scored decisions through the `systemone` endpoint |
| Embedding | No | Token Plan does not provide an embeddings API |
| Rerank | No | Token Plan does not provide a rerank API |
| Realtime voice | No | Token Plan also lists `qwen-audio-3.0-realtime-plus`, but KiraAI has no realtime model type |

Text models use the OpenAI-compatible protocol. Image, video, TTS and STT models use the DashScope-native protocol under the same Token Plan domain, and decision models use the `systemone` endpoint. The plugin derives the native origin from the configured base URL.

The `auto` LLM model rejects the `tool_choice` parameter, so the client removes it automatically for that model.

## Why a separate provider

The built-in Aliyun Bailian provider cannot connect to Token Plan:

- Token Plan uses dedicated endpoints (`token-plan.*.maas.aliyuncs.com`), not the DashScope endpoints derived by the built-in provider.
- Token Plan uses dedicated `sk-sp-` API keys that are not interchangeable with pay-as-you-go `sk-` keys.
- Token Plan's `GET /models` returns one mixed list; the built-in provider merges models using DashScope naming conventions and cannot classify Token Plan capabilities correctly.

## Installation

1. Place this directory under `data/plugins/` (for example `data/plugins/kira-ai-plugin-qwen-token-plan/`).
2. Restart KiraAI. The plugin is enabled by default; if it was disabled before, enable it in WebUI → Plugins.
3. Open WebUI → Providers, add a provider and choose **Qwen Token Plan** (`QwenTokenPlan`).
4. Enter the Token Plan API key and select the region.
5. Create a model for each capability you need and use "Fetch Models" to pick from your subscription (the built-in catalog is used when the remote listing is unavailable), or register other model IDs manually.

## Configuration

Provider settings:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `api_key` | sensitive | empty | Token Plan key starting with `sk-sp-`, created under Subscription in the Bailian console |
| `region` | string | `beijing` | `beijing` or `singapore`; the key must belong to the same region. Personal Edition currently supports Beijing only |
| `base_url` | string | empty | Optional override; leave empty to derive the endpoint from the region. A custom endpoint should end with `/compatible-mode/v1`; native multimodal requests use its origin |
| `section_advanced.headers` | json | `{}` | Extra headers forwarded to every Token Plan API request |

LLM model settings:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `timeout` | integer | `120` | Request timeout in seconds |
| `section_advanced.temperature` | float | unset | Sampling temperature |
| `section_advanced.extra_body` | json | `{}` | Extra fields merged into the request body |

Image model settings:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `size` | string | `auto` | Image size such as `1024*1024` or `1280*720`; `auto` or empty lets the model decide |
| `negative_prompt` | string | empty | Content to avoid (supported by some models) |
| `prompt_extend` | switch | `true` | Smart prompt rewrite (supported by some models) |
| `watermark` | switch | `false` | Add a watermark |
| `seed` | integer | unset | Optional seed for reproducibility |
| `timeout` | integer | `120` | Generation timeout in seconds |

Video model settings:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `resolution` | string | `720P` | `480P`, `720P` or `1080P` |
| `ratio` | string | empty | e.g. `16:9`, `9:16`, `1:1`; empty uses the model default. I2V follows the first frame and ignores this |
| `duration` | integer | `5` | Video duration in seconds (3-15) |
| `watermark` | switch | `false` | Add a watermark |
| `seed` | integer | unset | Optional seed for reproducibility |
| `timeout` | integer | `900` | Maximum time to wait for the async task, in seconds |

TTS model settings:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `voice` | string | `longanhuan_v3.6` | System voice or cloned voice ID from the Bailian console |
| `audio_format` | string | `mp3` | `mp3`, `wav`, `pcm` or `opus` |
| `sample_rate` | integer | `22050` | Output sample rate in Hz |
| `timeout` | integer | `60` | Synthesis and download timeout in seconds |

STT model settings:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `audio_format` | string | empty | Input format such as `wav`, `mp3` or `pcm`; empty infers it from the audio MIME type |
| `sample_rate` | integer | `16000` | Input sample rate in Hz |
| `language_hints` | string | `zh,en` | Comma-separated language hints |
| `timeout` | integer | `120` | Recognition timeout in seconds |

Decision model settings:

| Key | Type | Default | Description |
| --- | --- | --- | --- |
| `timeout` | integer | `30` | Decision request timeout in seconds |

## Model catalog

The plugin calls the OpenAI-compatible `GET {base_url}/models` endpoint and classifies the result by capability (LLM / image / video / TTS / STT / decision), so models added to the subscription show up automatically in "Fetch Models". Results are cached for 5 minutes.

When the remote request fails (network error, invalid key, etc.) the plugin falls back to the built-in catalog below. The built-in catalog also enriches remote entries with names and descriptions; remote `realtime` models are skipped because KiraAI has no matching model type. The tables list built-in catalog models; other model IDs available to the subscription can be registered manually.

### LLM

| Model ID | Notes |
| --- | --- |
| `auto` | Smart routing across Token Plan models; cannot use `tool_choice` |
| `qwen4-max` | Flagship reasoning, vision and text generation |
| `qwen3.8-max` | Reasoning, vision and text generation |
| `qwen3.8-flash` | Fast reasoning, vision and text generation |
| `qwen3.7-max` | Reasoning and text generation |
| `qwen3.7-plus` | Reasoning, vision and text generation |
| `qwen3.6-flash` | Fast reasoning, vision and text generation |
| `deepseek-v4.1-flash` | Reasoning, vision and text generation |
| `deepseek-v4.1-flash-1017` | Snapshot of `deepseek-v4.1-flash` |
| `deepseek-v4-pro` | Reasoning and text generation |
| `deepseek-v4-pro-0813` | Snapshot of `deepseek-v4-pro` |
| `deepseek-v4-flash-0731` | Snapshot |
| `glm-5.3` | Reasoning and text generation |
| `glm-5.2` | Reasoning and text generation |

### Image

| Model ID | Notes |
| --- | --- |
| `qwen-image-3.0-pro` | Generation and editing; supports `negative_prompt` |
| `wan2.7-image` | Generation and editing with reference images |
| `wan2.7-image-pro` | Higher-fidelity generation and editing |

### Video

| Model ID | Notes |
| --- | --- |
| `wan3.0-video` | Text-to-video; one reference image is used as the first frame, several as references |
| `happyhorse-1.1-t2v` | Text-to-video with selectable aspect ratio |
| `happyhorse-1.1-i2v` | Image-to-video; requires exactly one first-frame image |
| `happyhorse-1.1-r2v` | Reference-to-video; accepts 1-9 reference images |

### Speech and decision

| Capability | Model ID | Notes |
| --- | --- | --- |
| TTS | `qwen-audio-3.0-tts-plus` | Speech synthesis |
| STT | `qwen-audio-3.0-asr-flash` | Speech recognition, up to 5 minutes per request |
| Decision | `decision-model-preview` | Yes/no, choice and score decisions |

`qwen-audio-3.0-realtime-plus` is also part of Token Plan but has no matching KiraAI model type.

## Troubleshooting

| Symptom | Likely cause |
| --- | --- |
| HTTP 401 | The key is not an `sk-sp-` Token Plan key, or the key does not match the selected region |
| HTTP 404 model not found | The model ID is not enabled for the subscription; check the ID or register it manually |
| Requests fail only with `auto` | `auto` does not accept `tool_choice`; the provider removes it automatically, so custom clients should do the same |
| Empty model list after adding the provider | The plugin calls `GET /models` and falls back to the built-in catalog on failure; if both are empty, check the key, region and requested capability |
| Image request rejected the size | Use the `WIDTH*HEIGHT` form and a size the model supports |
| Image edit fails immediately | The selected model or subscription does not accept reference images |
| Video task ends with `InvalidParameter` | Check `resolution`, `ratio` (ignored by I2V) and `duration` (3-15) |
| Video task timed out | Raise the video `timeout`; generated video URLs expire after 24 hours |
| TTS fails with a voice error | The voice ID does not belong to the selected TTS model; copy it from the Bailian console |
| STT returns empty or wrong text | Set `audio_format` explicitly when the MIME type is ambiguous |

## Usage restriction

Alibaba Cloud restricts Token Plan subscriptions (including Personal Edition and Coding Plan) to AI coding tools and OpenClaw-type agents. Custom applications and backend services are not officially supported, and misuse may suspend the subscription or revoke the key. Review the current official Token Plan terms before using this provider with KiraAI.
