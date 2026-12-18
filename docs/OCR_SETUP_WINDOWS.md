# Optional OCR on Windows (Tesseract)

OCR is **optional**. Without it the engine still parses every PDF and DOCX that has a
text layer; only image-only (scanned) pages need OCR. When OCR is off or Tesseract is
missing, the API says so (`ocr.state = disabled` / `unavailable`, HTTP 503
`ocr_unavailable` for image-only CVs) and the OCR tests are skipped. Nothing is ever
downloaded automatically.

As of Phase 2.1 Tesseract is **not installed** in the development environment, so no OCR
recognition accuracy has been measured (see docs/EVALUATION.md). The OCR tests that do
run use a scripted fake engine: they check the pipeline (page selection, coordinates,
de-duplication, timeouts), not recognition quality.

## 1. Install Tesseract (once, by you)

1. Open <https://github.com/UB-Mannheim/tesseract/wiki> in your browser. This is the
   Windows build maintained by the University Library Mannheim (Apache-2.0 licensed).
2. Download the latest **64-bit installer** (`tesseract-ocr-w64-setup-5.x.x.exe`).
3. Run it. Keep the default folder `C:\Program Files\Tesseract-OCR`.
   English is included; tick extra languages under *Additional language data* only if
   you need them.
4. You do not need to change PATH: the engine is told where Tesseract is (step 3).

## 2. Check the installation

Open a **new** PowerShell window and run:

```powershell
& "C:\Program Files\Tesseract-OCR\tesseract.exe" --version
```

You should see `tesseract v5...` and a list of libraries. If PowerShell says the file is
not found, check the folder you chose in the installer.

## 3. Tell the engine where Tesseract is

In the project folder, create or edit `.env` (copy `.env.example` if you have no `.env`)
and set:

```
ATS_OCR_ENABLED=true
ATS_TESSERACT_CMD=C:\Program Files\Tesseract-OCR\tesseract.exe
ATS_OCR_LANGUAGE=eng
```

Other OCR settings (`ATS_OCR_MAX_PAGES`, `ATS_OCR_TIMEOUT_SECONDS`) have safe defaults;
see `.env.example`. To switch OCR off again, set `ATS_OCR_ENABLED=false`.

## 4. Check that the engine finds it

```powershell
.\.venv\Scripts\python.exe -c "from ats_engine.parsing.ocr import TesseractOCREngine; e = TesseractOCREngine(tesseract_cmd=r'C:\Program Files\Tesseract-OCR\tesseract.exe', language='eng', page_segmentation_mode=3); print(e.is_available(), e.engine_version())"
```

`True 5.x.x` means the engine can use it. The readiness endpoint (`GET /health/ready`)
shows `ocr.enabled` and `ocr.installed`; *installed* only means pytesseract is present and
a Tesseract path is configured or on PATH. It does not run Tesseract, so use the command
above to confirm.

## 5. Run the OCR tests

```powershell
$env:ATS_TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
.\.venv\Scripts\python.exe -m pytest tests\parsing\test_ocr.py -v
```

With Tesseract present, the real-engine test runs instead of being skipped.

## 6. Measure OCR accuracy (the OCR evaluation set)

The synthetic OCR set (`evaluation/datasets/parsing_v2/ocr`: clean 300 dpi, low
resolution 100 dpi, rotated 2°, noise and blur, technical terms, multi-column, mixed
native/scanned pages) is evaluated with:

```powershell
$env:PYTHONIOENCODING = "utf-8"
$env:ATS_TESSERACT_CMD = "C:\Program Files\Tesseract-OCR\tesseract.exe"
.\.venv\Scripts\python.exe evaluation\tools\run_parsing_benchmark_v2.py --label ocr --datasets ocr --skip-isolated --skip-security
```

The report (`evaluation/metrics_reports/parsing_v2_ocr.md`) gives CER, WER and
critical-field recall per OCR category. Without Tesseract the run is recorded as
*skipped*, and no accuracy number is produced.

## Troubleshooting

| Symptom | Fix |
|---|---|
| `ocr.state = unavailable` | `ATS_TESSERACT_CMD` path is wrong, or the API was started before `.env` was edited (restart it). |
| `TesseractNotFoundError` in a script | Pass `tesseract_cmd=` as in step 4, or set `ATS_TESSERACT_CMD`. |
| Very slow OCR | Lower `ocr.dpi` in a new parsing config version, or `ATS_OCR_MAX_PAGES`. |
| Wrong language | Install the language data in the installer and set `ATS_OCR_LANGUAGE` (e.g. `eng+deu`). |
