FROM python:3.13-slim-bookworm@sha256:b4409e44a3e971621ee4bc2f3dc7a53859980685d261ab7a3a7bd4f0b84445c7 AS build
RUN apt-get update && apt-get install -y --no-install-recommends build-essential cmake && rm -rf /var/lib/apt/lists/*
COPY llama-source.tar.gz /tmp/llama-source.tar.gz
ARG LLAMA_SOURCE_SHA256
RUN echo "$LLAMA_SOURCE_SHA256  /tmp/llama-source.tar.gz" | sha256sum -c - && mkdir /src && tar -xzf /tmp/llama-source.tar.gz -C /src --strip-components=1
RUN cmake -S /src -B /src/build -DCMAKE_BUILD_TYPE=Release -DGGML_CUDA=OFF -DGGML_METAL=OFF -DGGML_VULKAN=OFF -DGGML_NATIVE=OFF -DLLAMA_CURL=OFF -DLLAMA_BUILD_UI=OFF -DLLAMA_USE_PREBUILT_UI=OFF -DLLAMA_BUILD_TESTS=OFF -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON -DBUILD_SHARED_LIBS=OFF && cmake --build /src/build --target llama-server -j 2
FROM python:3.13-slim-bookworm@sha256:b4409e44a3e971621ee4bc2f3dc7a53859980685d261ab7a3a7bd4f0b84445c7
RUN apt-get update && apt-get install -y --no-install-recommends libgomp1 libstdc++6 && rm -rf /var/lib/apt/lists/*
COPY --from=build /src/build/bin/llama-server /usr/local/bin/llama-server
COPY LLAMA-LICENSE.txt QWEN-LICENSE.txt manifest.json /usr/share/doc/alfa-qwen/
ENV OMP_NUM_THREADS=2 HOME=/tmp
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["llama-server"]
CMD ["--model", "/models/qwen2.5-1.5b-instruct-q4_k_m.gguf", "--alias", "qwen2.5-1.5b-instruct", "--host", "0.0.0.0", "--port", "8080", "--ctx-size", "1024", "--threads", "2", "--threads-batch", "2", "--parallel", "1", "--n-gpu-layers", "0", "--batch-size", "128", "--ubatch-size", "64", "--no-webui"]
