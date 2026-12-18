# NLP dependencies: installation

The extraction engine itself needs **no** language model. It is rule-based and uses `rapidfuzz` for restricted fuzzy matching, which is optional: fuzzy matching is simply skipped if `rapidfuzz` is missing. The application never downloads a model, at startup or at any other time.

spaCy is used **only** by evaluation Baseline B (`evaluation/baselines/extraction_baselines.py`), to compare the engine against a standard PhraseMatcher + NER approach. You need it only to run that baseline.

## Install (explicit, manual)

From the project root, in the existing virtual environment. This does not replace the environment:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[nlp]"
```

```powershell
.\.venv\Scripts\python.exe -m spacy download en_core_web_sm
```

Versions used in this project's measurements: spaCy 3.8.x, en_core_web_sm 3.8.0, rapidfuzz 3.x. The exact versions are recorded in `evaluation/benchmarks/freeze/phase3.json`. `en_core_web_sm` is a small statistical pipeline, not a transformer model.

`spacy download` fetches the model package from the spaCy releases on GitHub. Run it only when you intend to. If the model is missing, `ats_engine.extraction.nlp.load_spacy_model` raises a `ConfigurationError` that contains this install command; it never tries to download.

## Without spaCy

```powershell
.\.venv\Scripts\python.exe evaluation\tools\run_extraction_benchmark.py --split dev --skip-baseline-b
```

All application features and all tests run without spaCy. The spaCy loader test checks only that loading never downloads anything.
