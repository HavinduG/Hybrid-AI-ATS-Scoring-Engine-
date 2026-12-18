# Local models

The application uses one model, all-MiniLM-L6-v2, and only when semantic retrieval is switched on
([SEMANTIC_MATCHING.md](SEMANTIC_MATCHING.md)); it is off by default. The others serve experiments only. This page covers
installing and loading the pinned models: two embedding models (below) and
two models that were tested and not adopted, the Cross-Encoder `ms-marco-MiniLM-L6-v2`
([metadata, output and results](CROSS_ENCODER_EVALUATION.md)) and the NLI model `nli-deberta-v3-small`
([metadata, output and results](NLI_EVALUATION.md)).

All four side by side: [PHASE5_FINAL_REPORT.md](PHASE5_FINAL_REPORT.md#models).

## Models

| | all-MiniLM-L6-v2 | all-mpnet-base-v2 |
|---|---|---|
| Source | https://huggingface.co/sentence-transformers/all-MiniLM-L6-v2 | https://huggingface.co/sentence-transformers/all-mpnet-base-v2 |
| Revision | `1110a243fdf4706b3f48f1d95db1a4f5529b4d41` | `e8c3b32edf5434bc2275fc9bab85f82640a19130` |
| Licence (as declared on the model page) | Apache-2.0 | Apache-2.0 |
| Architecture | `BertModel`, mean pooling, normalisation | `MPNetModel`, mean pooling, normalisation |
| Parameters | 22,713,216, float32 | 109,486,464, float32 |
| Embedding | 384 dimensions, unit length | 768 dimensions, unit length |
| Maximum input, including 2 special tokens | 256 tokens | 384 tokens |
| Device | CPU | CPU |
| Files | 9 files, 91,336,405 bytes | 9 files, 438,439,774 bytes |

Text over the limit is cut off silently by the library. The project's loader refuses it instead
([how to avoid it](SEMANTIC_EVALUATION.md)).

The registry is `config/models/<name>.json`: type (`embedding`, `cross-encoder` or `nli`), revision, licence, metadata, file sizes and the hashes
published by Hugging Face. `check` compares the metadata with the loaded model. Installation status and
location are not stored, because they differ per machine; `list` shows them. Left out of the download:
`pytorch_model.bin`, ONNX, OpenVINO, the training script, and `vocab.txt` (already in `tokenizer.json`).

### Install and check

The files go to `ATS_MODEL_CACHE_DIR` (README, "ML dependencies"). No account, key or extra package is
needed. Without `--model`, the commands use all-MiniLM-L6-v2. All four models work the same way.

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py list
```

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py install --model all-mpnet-base-v2
```

```powershell
.\.venv\Scripts\python.exe scripts\embedding_model.py check --model all-mpnet-base-v2
```

`install` is the only command that uses the network. It checks the free space first and every file
afterwards. `check` blocks the network, verifies the files, loads the model, compares it with the
registry, encodes a few fixed sentences, and prints timings and memory. Both exit with code 1 on a
failure. A missing or damaged file is named, together with the install command.

### Load the exact revision

```python
from ats_engine.semantic.models import get_model

model = get_model("all-mpnet-base-v2")  # nothing is imported or loaded yet
vectors = model.encode(["Led a team of five developers."])  # hash check, then load from disk
```

The loader uses `local_files_only=True`, `trust_remote_code=False`, safetensors and the CPU, and
never downloads. `get_model` keeps one model: asking for the other one releases the first, unless
your code still holds it.

### Measured (2026-12-16)

i5-1135G7, 16 GB RAM, 4 torch threads, model files on a hard disk. The models ran alternately, three
runs each, every run in its own process. **The laptop was on battery with a browser open**, so these
times are roughly twice those measured for MiniLM in step 4 (warm sentence 9 to 12 ms). Compare the two
columns with each other, not with older results.

| | all-MiniLM-L6-v2 | all-mpnet-base-v2 |
|---|---|---|
| Importing the libraries | 18.3 to 19.7 s | 18.4 to 19.6 s |
| Loading, weights dropped from the Windows file cache | 2.7 to 4.3 s | 10.6 to 12.3 s |
| Loading again in the same process | 0.36 to 0.43 s | 0.98 to 1.03 s |
| First short sentence | 35 to 38 ms | 96 to 99 ms |
| Next ones, median of 20 | 23 to 24 ms | 86 to 87 ms |
| Memory before imports / after imports | 35 / 390 MB | 35 / 390 MB |
| Memory after loading / after encoding (also the peak) | 499 / 503 MB | 830 / 834 MB |

Raw data: `evaluation/benchmarks/model_setup/step6.json`. Memory is the working set of the process.

### Smoke test

Raw cosine similarity with "Experience building web applications with Angular."

| Evidence | MiniLM | MPNet |
|---|---|---|
| Built portals in Angular for three years | 0.583 | 0.761 |
| The same work in React | 0.263 | 0.490 |
| "I have **no** experience building web applications with Angular." | **0.937** | **0.834** |
| Bakery work | 0.061 | 0.087 |

Both models rate the denial above the real evidence. Similarity measures shared topic and wording, not
whether a requirement is met, so it must never confirm one. Four sentences say nothing about which
model is better; see [MODEL_COMPARISON.md](MODEL_COMPARISON.md) for the comparison, with newer timings on
mains power.

### Offline check: method and limits

`check` replaces Python's socket functions with ones that refuse and record every call, points proxies
to a closed port, and sets the Hugging Face offline variables. No connection was attempted, and the
size and modification time of every file in the model folder stayed the same. Compiled code could
bypass this block, and the network adapter was not switched off, so this is not operating-system
isolation. The script reads only its own fixed sentences, never a CV or job description.

The file cache is dropped through a Windows call. The disk's own cache is not controlled, so the first
load after a restart can take longer.
