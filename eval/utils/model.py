from __future__ import annotations

import asyncio
import logging
import os
import threading
from collections.abc import Callable, Generator
from contextlib import contextmanager
from typing import Any

logger = logging.getLogger(__name__)


class ModelLoader:
    """
    Thread-safe model loader with lifecycle management.

    Features:
    - Double-checked locking for lazy initialization
    - Graceful degradation on load failures
    - Device configuration support
    - Explicit cleanup mechanism
    - Health check support
    """

    def __init__(
        self,
        loader_func: Callable[[], Any],
        name: str,
        device: int = -1,
    ) -> None:
        """
        Initialize model loader.

        Args:
            loader_func: Function to call to load the model
            name: Name/identifier for the model
            device: Device to use (-1 for CPU, 0+ for GPU)
        """
        self._loader_func = loader_func
        self._name = name
        self._device = device

        self._model: Any = None
        self._load_lock = threading.Lock()
        self._load_error: Exception | None = None
        self._load_attempted = False

    @property
    def name(self) -> str:
        """Get the model name."""
        return self._name

    @property
    def device(self) -> int:
        """Get the device setting."""
        return self._device

    def is_loaded(self) -> bool:
        """Check if model is loaded successfully."""
        return self._model is not None

    def is_healthy(self) -> bool:
        """Check if model is available (either loaded or not attempted)."""
        if self._model is not None:
            return True
        if self._load_attempted:
            return False
        return True  # Not loaded yet, could still succeed

    def get_load_error(self) -> Exception | None:
        """Get the error that occurred during loading, if any."""
        return self._load_error

    def load(self, force: bool = False) -> bool:
        """
        Load the model.

        Args:
            force: Force reload even if already loaded

        Returns:
            True if load succeeded, False otherwise
        """
        if not force and self._model is not None:
            return True

        with self._load_lock:
            # Double-check after acquiring lock
            if not force and self._model is not None:
                return True

            self._load_attempted = True
            try:
                logger.info(f"Loading model: {self._name}")
                self._model = self._loader_func()
                self._load_error = None
                logger.info(f"Model loaded successfully: {self._name}")
                return True
            except Exception as e:
                self._load_error = e
                logger.error(f"Failed to load model {self._name}: {e}", exc_info=True)
                return False

    def unload(self) -> None:
        """Unload the model and free resources."""
        with self._load_lock:
            if self._model is None:
                return

            try:
                # Try to call cleanup if available
                if hasattr(self._model, "close"):
                    self._model.close()
                elif hasattr(self._model, "cpu"):
                    self._model.cpu()
                # Force garbage collection for large models
                import gc

                gc.collect()

                logger.info(f"Model unloaded: {self._name}")
            except Exception as e:
                logger.warning(f"Error unloading model {self._name}: {e}", exc_info=True)
            finally:
                self._model = None

    def get(self, fallback: Any = None) -> Any:
        """
        Get the model, loading it if necessary.

        Args:
            fallback: Value to return if model loading fails

        Returns:
            The loaded model or fallback value
        """
        if self._model is None:
            if not self.load():
                logger.warning(f"Model {self._name} not available, using fallback")
                return fallback

        return self._model

    @contextmanager
    def use(self, fallback: Any = None) -> Generator[Any, None, None]:
        """
        Context manager for using the model temporarily.

        Args:
            fallback: Value to use if model unavailable

        Yields:
            The model instance
        """
        model = self.get(fallback)
        try:
            yield model
        finally:
            pass  # Resources are managed by the loader

    def health_check(self) -> dict[str, Any]:
        """
        Get health status of the model.

        Returns:
            Dictionary with health information
        """
        return {
            "name": self._name,
            "loaded": self.is_loaded(),
            "healthy": self.is_healthy(),
            "device": self._device,
            "load_error": str(self._load_error) if self._load_error else None,
        }


# Global model loader registry
_model_loaders: dict[str, ModelLoader] = {}
_loaders_lock = threading.Lock()


def get_model_loader(
    name: str,
    loader_func: Callable[[], Any],
    device: int = -1,
) -> ModelLoader:
    """
    Get or create a model loader.

    Args:
        name: Name/identifier for the model
        loader_func: Function to call to load the model
        device: Device to use (-1 for CPU, 0+ for GPU)

    Returns:
        ModelLoader instance
    """
    with _loaders_lock:
        if name not in _model_loaders:
            _model_loaders[name] = ModelLoader(loader_func, name, device)
        return _model_loaders[name]


def load_model(name: str) -> bool:
    """
    Load a model by name.

    Args:
        name: Name of the model to load

    Returns:
        True if load succeeded
    """
    loader = _model_loaders.get(name)
    if loader:
        return loader.load()
    return False


def get_model(name: str, fallback: Any = None) -> Any:
    """
    Get a loaded model by name.

    Args:
        name: Name of the model
        fallback: Fallback value if model unavailable

    Returns:
        The loaded model or fallback
    """
    loader = _model_loaders.get(name)
    if loader:
        return loader.get(fallback)
    return fallback


def unload_model(name: str) -> None:
    """
    Unload a model by name.

    Args:
        name: Name of the model to unload
    """
    loader = _model_loaders.get(name)
    if loader:
        loader.unload()


def unload_all_models() -> None:
    """Unload all models."""
    with _loaders_lock:
        for loader in _model_loaders.values():
            loader.unload()


def get_all_health() -> dict[str, dict[str, Any]]:
    """
    Get health status of all registered models.

    Returns:
        Dictionary mapping model names to health info
    """
    with _loaders_lock:
        return {name: loader.health_check() for name, loader in _model_loaders.items()}


# Async wrapper for model loading
async def load_model_async(name: str, force: bool = False) -> bool:
    """
    Load a model asynchronously.

    Args:
        name: Name of the model to load
        force: Force reload

    Returns:
        True if load succeeded
    """
    loop = asyncio.get_event_loop()
    return await loop.run_in_executor(
        None,
        lambda: load_model(name)
        if not force
        else (_model_loaders[name].load(force) if name in _model_loaders else False),
    )


# Device configuration helper
def get_device_setting(env_var: str = "PULSETRACE_MODEL_DEVICE") -> int:
    """
    Get device setting from environment or auto-detect.

    Args:
        env_var: Environment variable name

    Returns:
        Device number (-1 for CPU, 0+ for GPU)
    """
    device_str = os.getenv(env_var, "auto")

    if device_str == "auto":
        # Try to detect CUDA
        try:
            import torch

            return 0 if torch.cuda.is_available() else -1
        except (ImportError, Exception):
            return -1
    elif device_str == "cpu":
        return -1
    else:
        try:
            return int(device_str)
        except ValueError:
            logger.warning(f"Invalid device setting: {device_str}, using CPU")
            return -1


# Graceful degradation decorator
def with_graceful_degradation(
    fallback_value: Any = None,
    fallback_verdict: str = "unknown",
    fallback_confidence: float = 0.0,
) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
    """
    Decorator to handle model failures gracefully.

    Args:
        fallback_value: Value to return on failure
        fallback_verdict: Verdict to use on failure
        fallback_confidence: Confidence to use on failure

    Returns:
        Decorator function
    """

    def decorator(func: Callable[..., Any]) -> Callable[..., Any]:
        def wrapper(*args: Any, **kwargs: Any) -> Any:
            try:
                return func(*args, **kwargs)
            except Exception as e:
                logger.warning(f"Model function failed: {func.__name__}: {e}", exc_info=True)

                # Check if expected to return EvaluationResult
                if "span" in kwargs:
                    from datetime import UTC, datetime
                    from uuid import uuid4

                    from pulsetrace_core.models import EvaluationResult

                    span = kwargs["span"]
                    return EvaluationResult(
                        result_id=uuid4(),
                        span_id=span.span_id,
                        trace_id=span.trace_id,
                        evaluation_type=kwargs.get("evaluation_type", "quality_regression"),
                        tier_used=kwargs.get("tier_used", 1),
                        score=0.0,
                        confidence=fallback_confidence,
                        verdict=fallback_verdict,  # type: ignore[arg-type]
                        details={"error": str(e)},
                        latency_ms=0.0,
                        timestamp=datetime.now(tz=UTC),
                        llm_call_made=False,
                    )

                return fallback_value

        return wrapper

    return decorator
