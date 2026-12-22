"""AI module for StudyGuardian (local Ollama integration)."""

from study_guardian.ai.ollama_client import OllamaClient, OllamaError, ScreenAnalysisResult

__all__ = ["OllamaClient", "OllamaError", "ScreenAnalysisResult"]
