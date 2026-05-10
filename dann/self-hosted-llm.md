# Self-Hosted LLM for Dann of Thursday

Goal: replace the current `llama3.2` (3B) model in Dann with a more capable open-source LLM that still has good voice-assistant latency.

## Current Stack

| Layer | Tool | Notes |
|---|---|---|
| Wake word | OpenWakeWord | Custom "ok Dann" `.onnx` model |
| STT | Faster Whisper | `base` model, runs on CPU |
| LLM | Ollama + llama3.2 | 3B model, fast but limited |
| TTS | Piper | `en_GB-northern_english_male-medium` |
| Code mode | Claude Code via MCP | Bypasses Ollama entirely |

## The Problem

`llama3.2` (3B) is fast but weak for complex tasks. For a voice assistant that also handles code-mode queries, something smarter is needed without killing response latency.

## Recommended Models

| Model | VRAM needed (Q4) | Quality | Latency (voice) | Best for |
|---|---|---|---|---|
| Qwen2.5 7B | ~5GB | Good | Excellent | Daily voice use |
| Mistral 12B | ~8GB | Very Good | Great | Balanced option |
| Qwen2.5 32B | ~20GB | Excellent | Okay | Deeper reasoning |
| Llama 3.3 70B | ~40GB | Best | Slow on consumer HW | Cloud/multi-GPU |
| DeepSeek-R1 14B | ~10GB | Excellent (reasoning) | Good | Complex tasks |

**Best pick for Dann:** `Qwen2.5-Coder-14B` or `Mistral-Small-3.1` (12B)
- Smart enough to be useful in code mode
- Fast enough that voice latency stays acceptable

## Integration with Dann

Since Dann already uses Ollama, the integration requires only a config change:

```yaml
# config.yaml
ollama:
  base_url: http://localhost:11434   # or http://ai-box.local:11434 if on a separate machine
  model: qwen2.5-coder:14b          # was: llama3.2
  temperature: 0.7
  max_tokens: 80
```

If running on a separate dedicated machine, expose Ollama over the network:

```bash
OLLAMA_HOST=0.0.0.0 ollama serve
```

No code changes needed — Dann's `orchestrator.py` picks up the model from config.

## Decision Log

- 2026-04-28: Started researching self-hosted LLM upgrade. Leaning toward Qwen2.5-Coder 14B on a dedicated box (Mac Mini M4 Pro or RTX 4090 build). See [hardware-options.md](./hardware-options.md).
