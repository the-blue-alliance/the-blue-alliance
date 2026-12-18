"""BPR README diagram assets and SVG generator scripts.

Regenerate diagrams from the repository root with `PYTHONPATH=src`:

    PYTHONPATH=src uv run python3 -m backend.common.predictions.bpr.docs.gen_match_update
    PYTHONPATH=src uv run python3 -m backend.common.predictions.bpr.docs.gen_closeup
    PYTHONPATH=src uv run python3 -m backend.common.predictions.bpr.docs.gen_mini_season
    PYTHONPATH=src uv run python3 -m backend.common.predictions.bpr.docs.gen_season_web \\
        --tba-year 2026 --tba-key-file /path/to/tba_api_key
"""
