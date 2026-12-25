"""Deprecated publisher. The legacy whole-catalog uploader is disabled to protect the curated root page."""


def update_github_pages(limit: int = 5000) -> None:
    raise RuntimeError(
        "Legacy GitHub publishing is disabled: use the local Autopilot dashboard, "
        "which publishes validated generated paths only."
    )
