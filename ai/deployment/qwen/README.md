# Local Qwen CPU server

This optional text generator uses the official Apache-2.0 Qwen2.5-1.5B-Instruct
Q4_K_M GGUF. It is separate from the trained RuBERT credit classifier. Product
selection and numerical loan conditions remain the responsibility of application
code and the catalogue; generated prose is not a credit decision.

From the repository root:

```sh
python3 scripts/install-local-dialogue.py
python3 scripts/install-local-dialogue.py --start --docker-context colima-alfa-local-ai
```

The first command downloads and verifies 1,117,320,736 bytes outside Git under
`~/.cache/alfa-local-dialogue/`. Existing files are hashed again; mismatches fail.
The second also builds the pinned llama.cpp source and starts a new isolated
`alfa-qwen-cpu` container. It never replaces an existing named container.
Omit `--docker-context` on a Linux server using its default Docker daemon.
`--cache-dir` selects another local model directory; `--build` builds without
starting a container. The final JSON prints `model_dir` for a read-only bind mount.

Endpoint: `http://127.0.0.1:18091/v1/chat/completions`; model alias:
`qwen2.5-1.5b-instruct`. Runtime defaults are two CPU threads, one slot, context
1024, zero GPU layers and a 1280 MiB container memory limit. No external LLM,
OAuth credential, runtime model download or GPU is used. A complete product
stack must additionally share a private network with its AI service; this
standalone command publishes only localhost.

`manifest.json` pins source revision, public artifact URLs, size and SHA256.
The Dockerfile builds native Linux arm64/amd64 CPU code from the same verified
source archive; only arm64 has been exercised locally. Source and model licenses
are preserved alongside the manifest. Initial build requires internet for the
pinned source and OS packages; inference does not.

Set `CREDIT_LOCAL_LLM_MODEL=qwen2.5-1.5b-instruct` with the local URL and enable flag. The product Compose file sets these automatically. The configured read timeout is 30 seconds for CPU context processing.
