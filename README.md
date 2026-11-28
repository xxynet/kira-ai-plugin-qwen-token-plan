# Qwen Token Plan 提供商

简体中文 | [English](README.en.md)

本插件为 [KiraAI](https://github.com/KiraAI-Dev/KiraAI) 注册阿里云百炼 **Token Plan**（Qwen Token Plan）提供商，提供商格式名为 `QwenTokenPlan`。

- 插件版本：`1.0.0`
- 需要 KiraAI：`>= 3.4.0`
- 提供商格式：`QwenTokenPlan`

## 支持的模型客户端

| 能力 | 支持 | 说明 |
| --- | --- | --- |
| LLM（对话） | 是 | 支持非流式与流式对话、函数调用、`reasoning_content`，以及标准 OpenAI 兼容多模态消息中的图片输入 |
| 图像 | 是 | 通过原生多模态端点进行文生图与图片编辑；支持尺寸、反向提示词、提示词改写、水印与随机种子 |
| 视频 | 是 | 通过异步任务接口支持文生视频、首帧图生视频与参考生视频；支持分辨率、宽高比、时长、水印与随机种子 |
| TTS | 是 | 使用系统音色或克隆音色合成语音，输出 mp3/wav/pcm/opus |
| STT | 是 | 语音识别，单次音频最长 5 分钟 |
| 决策 | 是 | 通过 `systemone` 端点进行是/否、多选与评分决策 |
| 向量 | 否 | Token Plan 不提供 Embedding API |
| 重排 | 否 | Token Plan 不提供 Rerank API |
| 实时语音 | 否 | Token Plan 还提供 `qwen-audio-3.0-realtime-plus`，但 KiraAI 没有对应的实时模型类型 |

文本模型使用 OpenAI 兼容协议；图像、视频、TTS 与 STT 使用同一 Token Plan 域名下的 DashScope 原生协议，决策模型使用 `systemone` 端点。插件会从配置的 Base URL 推导原生请求的根地址。

`auto` 模型不接受 `tool_choice` 参数，客户端会在该模型下自动移除该参数。

## 为什么需要独立提供商

内置阿里云百炼提供商无法连接 Token Plan：

- Token Plan 使用专用端点（`token-plan.*.maas.aliyuncs.com`），不是内置提供商推导出的 DashScope 端点。
- Token Plan 使用专属 `sk-sp-` API Key，不能与按量付费的 `sk-` Key 混用。
- Token Plan 的 `GET /models` 返回一份混排列表，内置提供商按 DashScope 命名规则合并模型，无法正确区分 Token Plan 的能力类型。

## 安装

1. 将本目录放到 `data/plugins/` 下（例如 `data/plugins/kira-ai-plugin-qwen-token-plan/`）。
2. 重启 KiraAI。插件默认启用；若之前被禁用，请在 WebUI → 插件 中启用。
3. 打开 WebUI → 提供商，添加提供商并选择 **Qwen Token Plan**（`QwenTokenPlan`）。
4. 填写 Token Plan API Key 并选择地域。
5. 按需要的能力分别创建模型：使用「从远端获取模型」选择订阅中的模型（远程不可用时使用内置目录），或手动登记其他模型 ID。

## 配置项

提供商配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `api_key` | sensitive | 空 | 以 `sk-sp-` 开头的 Token Plan Key，在百炼控制台「我的订阅」中生成 |
| `region` | string | `beijing` | 可选 `beijing` 或 `singapore`，Key 必须与地域匹配。个人版目前仅支持北京 |
| `base_url` | string | 空 | 可选覆盖；留空则按地域自动推导端点。自定义端点应以 `/compatible-mode/v1` 结尾，原生多模态请求会使用其根地址 |
| `section_advanced.headers` | json | `{}` | 附加到所有 Token Plan API 请求的额外请求头 |

LLM 模型配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `timeout` | integer | `120` | 请求超时（秒） |
| `section_advanced.temperature` | float | 未设置 | 采样温度 |
| `section_advanced.extra_body` | json | `{}` | 合并到请求体中的额外字段 |

图像模型配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `size` | string | `auto` | 图片尺寸，如 `1024*1024`、`1280*720`；`auto` 或留空由模型决定 |
| `negative_prompt` | string | 空 | 反向提示词（仅部分模型支持） |
| `prompt_extend` | switch | `true` | 智能改写提示词（仅部分模型支持） |
| `watermark` | switch | `false` | 是否添加水印 |
| `seed` | integer | 未设置 | 可选随机种子，用于提升可复现性 |
| `timeout` | integer | `120` | 生成超时（秒） |

视频模型配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `resolution` | string | `720P` | `480P`、`720P` 或 `1080P` |
| `ratio` | string | 空 | 如 `16:9`、`9:16`、`1:1`；留空使用模型默认值。首帧图生视频跟随首帧比例，忽略此项 |
| `duration` | integer | `5` | 视频时长（秒，3-15） |
| `watermark` | switch | `false` | 是否添加水印 |
| `seed` | integer | 未设置 | 可选随机种子，用于提升可复现性 |
| `timeout` | integer | `900` | 等待异步任务完成的最长时间（秒） |

TTS 模型配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `voice` | string | `longanhuan_v3.6` | 系统音色或百炼控制台中克隆的音色 ID |
| `audio_format` | string | `mp3` | `mp3`、`wav`、`pcm` 或 `opus` |
| `sample_rate` | integer | `22050` | 输出采样率（Hz） |
| `timeout` | integer | `60` | 合成与下载超时（秒） |

STT 模型配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `audio_format` | string | 空 | 输入音频格式，如 `wav`、`mp3`、`pcm`；留空则根据音频 MIME 自动判断 |
| `sample_rate` | integer | `16000` | 输入采样率（Hz） |
| `language_hints` | string | `zh,en` | 语言提示，用逗号分隔 |
| `timeout` | integer | `120` | 识别超时（秒） |

决策模型配置：

| 配置项 | 类型 | 默认值 | 说明 |
| --- | --- | --- | --- |
| `timeout` | integer | `30` | 决策请求超时（秒） |

## 模型目录

插件会调用 OpenAI 兼容端点的 `GET {base_url}/models` 获取远程模型，并按能力（LLM / 图像 / 视频 / TTS / STT / 决策）分类，订阅新增的模型会自动出现在「从远端获取模型」中。结果缓存 5 分钟。

远程请求失败（网络异常、Key 无效等）时回退到下方内置目录。内置目录同时用于补全远程条目的名称与说明；远端返回的 `realtime` 模型因 KiraAI 没有对应模型类型而被跳过。下表列出内置目录中的模型；订阅支持的其他模型 ID 也可以手动登记。

### LLM

| 模型 ID | 说明 |
| --- | --- |
| `auto` | 在 Token Plan 模型间智能路由；不能使用 `tool_choice` |
| `qwen4-max` | 旗舰推理、视觉与文本生成 |
| `qwen3.8-max` | 推理、视觉与文本生成 |
| `qwen3.8-flash` | 快速推理、视觉与文本生成 |
| `qwen3.7-max` | 推理与文本生成 |
| `qwen3.7-plus` | 推理、视觉与文本生成 |
| `qwen3.6-flash` | 快速推理、视觉与文本生成 |
| `deepseek-v4.1-flash` | 推理、视觉与文本生成 |
| `deepseek-v4.1-flash-1017` | `deepseek-v4.1-flash` 的快照 |
| `deepseek-v4-pro` | 推理与文本生成 |
| `deepseek-v4-pro-0813` | `deepseek-v4-pro` 的快照 |
| `deepseek-v4-flash-0731` | 快照 |
| `glm-5.3` | 推理与文本生成 |
| `glm-5.2` | 推理与文本生成 |

### 图像

| 模型 ID | 说明 |
| --- | --- |
| `qwen-image-3.0-pro` | 生成与编辑；支持 `negative_prompt` |
| `wan2.7-image` | 支持参考图的生成与编辑 |
| `wan2.7-image-pro` | 更高保真的生成与编辑 |

### 视频

| 模型 ID | 说明 |
| --- | --- |
| `wan3.0-video` | 文生视频；1 张参考图作为首帧，多张作为参考图 |
| `happyhorse-1.1-t2v` | 文生视频，可选择宽高比 |
| `happyhorse-1.1-i2v` | 图生视频，要求恰好 1 张首帧图 |
| `happyhorse-1.1-r2v` | 参考生视频，接受 1-9 张参考图 |

### 语音与决策

| 能力 | 模型 ID | 说明 |
| --- | --- | --- |
| TTS | `qwen-audio-3.0-tts-plus` | 语音合成 |
| STT | `qwen-audio-3.0-asr-flash` | 语音识别，单次最长 5 分钟 |
| 决策 | `decision-model-preview` | 是/否、多选与评分决策 |

`qwen-audio-3.0-realtime-plus` 也属于 Token Plan，但 KiraAI 没有对应的模型类型。

## 常见问题

| 现象 | 可能原因 |
| --- | --- |
| HTTP 401 | Key 不是 `sk-sp-` Token Plan Key，或 Key 与所选地域不匹配 |
| HTTP 404 model not found | 订阅未开通该模型；检查模型 ID 或手动登记 |
| 仅 `auto` 模型请求失败 | `auto` 不接受 `tool_choice`；本提供商会自动移除，自定义客户端也应同样处理 |
| 添加提供商后模型列表为空 | 插件会调用 `GET /models`，失败时回退到内置目录；若两者都为空，检查 Key、地域与所请求的能力类型 |
| 图像请求提示尺寸无效 | 使用 `宽*高` 格式，并确保模型支持该尺寸 |
| 图片编辑立即失败 | 所选模型或订阅不接受参考图 |
| 视频任务返回 `InvalidParameter` | 检查 `resolution`、`ratio`（I2V 忽略此项）与 `duration`（3-15） |
| 视频任务超时 | 调大视频 `timeout`；生成的视频链接 24 小时后失效 |
| TTS 报音色错误 | 音色 ID 与所选 TTS 模型不匹配；请从百炼控制台复制 |
| STT 无结果或结果异常 | MIME 类型不明确时，显式设置 `audio_format` |

## 使用限制

阿里云将 Token Plan 订阅（含个人版与 Coding Plan）限制用于 AI 编码工具及 OpenClaw 类智能体。自建应用与后端服务不在官方支持范围内，违规使用可能导致订阅被暂停或密钥被封禁。在将本提供商用于 KiraAI 前，请查阅阿里云当前的 Token Plan 官方条款。
