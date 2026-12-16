# AdVerdict

Extract code.zip into code/ alongside dataset/ and run from the directory containing both. Use Python 3.12.

    python -m pip install -r code/requirements.txt && python code/main.py

The first run retrieves about 156 MB of Xenova/clip-vit-base-patch32 weights and tokenizer from Hugging Face, checks SHA-256 and caches them in models/. For offline use put tokenizer.json, vision_model_quantized.onnx and text_model_quantized.onnx directly in models/ first. CPU inference is local. Small numerical differences can change near-tied visual labels. No paid inference or credentials required.

The batch runs through FastAPI TestClient, checks worked allocations and writes output.csv, web/data.js and code/evaluation/. For interactive queries run python -m uvicorn main:app --app-dir code and open /docs. The standalone website is distributed separately.

Evidence retrieval uses brief TF-IDF, visible delivery records, reported revisions and settled outcomes. The allocator ranks eligible placements using historical efficiency within spending and capacity caps. It compares completed arms descriptively and estimates priced experiments separately. CLIP compares images and sampled video frames with eight text prompts in evidence.py. Its closest label is a hypothesis. It does not establish causality. The agent uses local vision-language inference and structured financial logic without a generative LLM.

The evaluator rechecks allocation evidence, caps, settlement, secondary limits, net contribution and test budget consistency. It shares the evidence loader. Pending secondary records and full holds are marked for review. Sample matches compare amounts by scope and ad only. The checks cannot certify all natural-language constraints, multi-delivery attribution, creative interpretation, experimental validity or timing. The trace pairs each request with its candidate records, metrics, visual observations, reasoning and verdict.