# Hardware Options for Self-Hosted AI Inference

Pricing and specs for running a capable LLM locally to power Dann of Thursday.
Researched: 2026-04-28.

---

## Option A — GPU Upgrade to Existing PC (Cheapest)

Drop a GPU into an existing machine. Ollama handles multi-GPU automatically.

| GPU | VRAM | Models it runs well | Approx. price |
|---|---|---|---|
| RTX 4070 Ti Super | 16GB | Up to 14B @ Q4 | ~$550 |
| RTX 4080 Super | 16GB | Up to 14B @ Q4 | ~$650 |
| RTX 4090 | 24GB | Up to 30B @ Q4 | ~$1,600 |
| RTX 5090 (new) | 32GB | Up to 30B comfortably | ~$2,000 |

**Best value:** RTX 4090 at ~$1,600 — runs Qwen2.5 32B at Q4.

**Integration:** Zero software changes. Update `config.yaml` model name, done.

---

## Option B — Dedicated AI Box

Headless machine that Dann talks to over the local network.

| Config | Specs | Approx. price |
|---|---|---|
| Entry | Minisforum / Beelink mini PC + RTX 4070 Ti (eGPU) | ~$900 |
| Mid | Custom build: Ryzen 9 + 32GB RAM + RTX 4090 | ~$2,500 |
| High-end | i9 + 64GB RAM + RTX 4090 | ~$3,500 |

Always-on, runs silently in the background. Dann's `base_url` points to it.

---

## Option C — Dual GPU (For 70B Models)

Two RTX 4090s = 48GB VRAM combined. Runs Llama 3.3 70B at 4-bit quantization.

| Item | Cost |
|---|---|
| 2× RTX 4090 | ~$3,200 |
| ATX motherboard with 2× PCIe 16x | ~$250 |
| CPU + 64GB RAM + Case + 1200W PSU | ~$600 |
| **Total** | **~$4,000–$4,500** |

Ollama uses both GPUs automatically via `CUDA_VISIBLE_DEVICES`.

---

## Option D — Cloud Rental (No Hardware, Pay as You Go)

Good for testing models before committing to hardware.

| Provider | GPU | Price/hr | Notes |
|---|---|---|---|
| RunPod | RTX 4090 (24GB) | ~$0.44/hr | 14B models |
| RunPod | A100 80GB | ~$1.99/hr | 70B easily |
| Vast.ai | RTX 3090 | ~$0.25/hr | Cheapest option |
| Lambda Labs | A100 40GB | ~$1.29/hr | Reliable |

**Monthly cost at 4 hrs/day:** ~$50–$240/mo.

Use RunPod to test a model for a weekend (~$10–$20) before buying hardware.

---

## Option E — Pre-built Inference Appliances

No building required. Plug in and run.

| Product | Key Specs | Price |
|---|---|---|
| NVIDIA DGX Spark | GB10 chip, 128GB unified memory | ~$3,000 |
| Mac Studio M3 Ultra | 192GB unified memory | ~$3,999 |
| **Mac Mini M4 Pro** | 48GB unified memory | **~$1,399** |

### Mac Mini M4 Pro — Best Quiet Option

- 48GB unified memory = can run 70B models in MLX (Apple's ML framework)
- Ollama runs natively on macOS with Apple Silicon acceleration
- Silent, low power (~30W), always-on friendly
- Fits under a desk, no cable management nightmare
- No assembly, no compatibility issues

Install Ollama, pull a model, point `dann/config.yaml` at it. Done.

---

## Recommendation

| Goal | Pick | Cost |
|---|---|---|
| Cheapest path | RTX 4090 in existing PC | ~$1,600 |
| Clean dedicated box | Mac Mini M4 Pro | ~$1,399 |
| Best quality (70B) | Custom dual-4090 build | ~$4,000–$4,500 |
| Test first, buy later | RunPod A100 rental | ~$2/hr |

**Personal lean:** Mac Mini M4 Pro. Silent, reliable, no driver headaches, handles 70B,
and Ollama on macOS has excellent Apple Silicon support.
