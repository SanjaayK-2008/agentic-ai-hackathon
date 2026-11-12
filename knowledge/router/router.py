import hashlib
import logging
from pathlib import Path
from typing import Optional

try:
    import joblib
    import numpy as np
    JOBLIB_AVAILABLE = True
except ImportError:
    JOBLIB_AVAILABLE = False

from knowledge.config import LARGE_MODEL, SMALL_MODEL
from knowledge.contracts import RouteDecision
from knowledge.ingest import embed

logger = logging.getLogger("knowledge.router")
DEFAULT_MODEL_PATH = Path(__file__).resolve().parent / "model.joblib"
NODE_ORDER = ["pm", "architect", "developer", "qa", "security", "devops"]


class DifficultyRouter:
    def __init__(self, model_path: Optional[Path | str] = None):
        self.model_path = Path(model_path or DEFAULT_MODEL_PATH)
        self._bundle = None
        self._load_model()
        self._model_hash = self._compute_hash()

    def _compute_hash(self) -> str:
        try:
            if self._bundle is None or not self.model_path.is_file():
                return "heuristic"
            return hashlib.sha256(self.model_path.read_bytes()).hexdigest()[:12]
        except Exception as exc:
            logger.warning("Failed hashing router model (%s)", exc)
            return "heuristic"

    def model_hash(self) -> str:
        """Identifier of the model that made a decision; 'heuristic' when absent."""
        return self._model_hash

    def _load_model(self) -> None:
        if not JOBLIB_AVAILABLE or not self.model_path.is_file():
            return
        try:
            self._bundle = joblib.load(self.model_path)
        except Exception as exc:
            logger.warning("Failed to load router model (%s), using fail-safe", exc)
            self._bundle = None

    def _heuristic(self, task_text: str, node_clean: str) -> RouteDecision:
        is_payment_auth = any(k in task_text.lower() for k in ["payment", "charge", "auth", "security", "migration"])
        p_hard = 0.85 if is_payment_auth else 0.15
        if node_clean == "security" and p_hard > 0.3:
            return RouteDecision(model=LARGE_MODEL, p_hard=p_hard, reason="sensitive security task", node=node_clean)
        if p_hard >= 0.5:
            return RouteDecision(model=LARGE_MODEL, p_hard=p_hard, reason="fail safe", node=node_clean)
        return RouteDecision(model=SMALL_MODEL, p_hard=p_hard, reason="standard task", node=node_clean)

    def route(
        self,
        task_text: str,
        node: str,
        num_files: int = 1,
        has_new_api: bool = False,
    ) -> RouteDecision:
        node_clean = (node or "developer").strip().lower()

        # Policy 1: pm and architect always large model
        if node_clean in ("pm", "architect"):
            return RouteDecision(model=LARGE_MODEL, p_hard=1.0, reason="high-reasoning node", node=node_clean)

        # Policy 2: Fail-safe if model missing or on exception
        if not self._bundle or "model" not in self._bundle:
            return self._heuristic(task_text, node_clean)

        try:
            model = self._bundle["model"]
            threshold = float(self._bundle.get("threshold", 0.5))

            try:
                emb = np.asarray(embed([task_text]), dtype=float)
                if emb.ndim > 1:
                    emb = emb[0]
                emb = emb.ravel()
            except Exception as exc:
                logger.warning("Embedding unavailable (%s); using heuristic fallback", exc)
                return self._heuristic(task_text, node_clean)
            node_vec = [1.0 if node_clean == n else 0.0 for n in NODE_ORDER]
            features = np.array([emb.tolist() + [float(num_files), 1.0 if has_new_api else 0.0] + node_vec])

            if hasattr(model, "predict_proba"):
                p_hard = float(np.asarray(model.predict_proba(features), dtype=float).ravel()[1])
            else:
                p_hard = float(np.asarray(model.predict(features), dtype=float).ravel()[0])

            # Clamp p_hard to [0, 1]
            p_hard = max(0.0, min(1.0, p_hard))

            # Policy 3: node security with p_hard > 0.3 -> large
            if node_clean == "security" and p_hard > 0.3:
                return RouteDecision(model=LARGE_MODEL, p_hard=p_hard, reason="sensitive security task", node=node_clean)

            # Policy 4: p_hard >= threshold -> large
            if p_hard >= threshold:
                return RouteDecision(model=LARGE_MODEL, p_hard=p_hard, reason="high difficulty score", node=node_clean)

            return RouteDecision(model=SMALL_MODEL, p_hard=p_hard, reason="standard task", node=node_clean)

        except Exception as exc:
            logger.warning("Routing error (%s); failing safe to large model", exc)
            return RouteDecision(model=LARGE_MODEL, p_hard=1.0, reason="fail safe", node=node_clean)
