"""Material ingestion from local files and the internet."""

from study_guardian.ingestion.file_loader import LoadedMaterial, load_local_file
from study_guardian.ingestion.web_fetcher import (
    WebSearchResult,
    fetch_url_content,
    search_web_materials,
)

__all__ = [
    "LoadedMaterial",
    "WebSearchResult",
    "load_local_file",
    "fetch_url_content",
    "search_web_materials",
]
