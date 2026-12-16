# AdVerdict AI

[Open the demo](https://adverdict-ai.vercel.app/) · [Explore the dashboard](https://adverdict-ai.vercel.app/#dashboard)

AdVerdict helps marketing teams decide which placements to fund and how much budget to hold back. The dashboard supports filtering, campaign comparisons, review flags and CSV export.

## Run locally

Open web/index.html in a browser. The standalone demo uses 12 fictional requests.

## Run the campaign agent

Use Python 3.12 and place the [HackerRank starter dataset](https://github.com/interviewstreet/hackerrank-orchestrate-december26) in dataset/ beside code/. Run the following from the repository root in a separate working copy. The batch replaces web/data.js with the generated report. Keep that report private.

    python -m pip install -r code/requirements.txt
    python code/main.py

See [the agent guide](code/README.md) for model downloads, API endpoints, evaluation and limitations. The public demo is a static snapshot. Local CLIP labels are hypotheses for creative tests.
