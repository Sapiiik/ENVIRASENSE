"""Loader model + prediksi + smoothing output model (SPEC §4.4, §5.4).

sklearn/joblib di-import lazy agar modul ini tetap bisa di-import
(dan dites) tanpa paket ML terpasang.
"""
from __future__ import annotations

import json
import math
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path

MODEL_FILE = "model.joblib"
META_FILE = "meta.json"


@dataclass
class Prediction:
    label: str
    confidence: float
    proba: dict[str, float] = field(default_factory=dict)


class Predictor:
    """Bungkus model sklearn + meta.json (urutan fitur, label, dll)."""

    def __init__(self, model, meta: dict, model_dir: str | Path = ""):
        self.model = model
        self.meta = meta
        self.model_dir = str(model_dir)
        self.features: list[str] = list(meta["features"])
        classes = getattr(model, "classes_", None)
        if classes is None:
            classes = meta.get("labels", [])
        self.classes: list[str] = [str(c) for c in classes]
        # nilai pengganti NaN opsional dari training (mis. median train)
        self.impute: dict[str, float] = dict(meta.get("impute") or {})
        self.allow_nan: bool = bool(meta.get("allow_nan", False))

    @classmethod
    def load(cls, model_dir: str | Path = "ml/models") -> "Predictor | None":
        """Return None jika model/meta belum ada atau sklearn/joblib tidak terpasang."""
        d = Path(model_dir)
        model_path, meta_path = d / MODEL_FILE, d / META_FILE
        if not model_path.is_file() or not meta_path.is_file():
            return None
        try:
            import joblib  # noqa: F401  (lazy)
            import sklearn  # noqa: F401
        except ImportError:
            return None
        meta = json.loads(meta_path.read_text(encoding="utf-8"))
        model = joblib.load(model_path)
        return cls(model, meta, d)

    def vector(self, feat: dict) -> list[float] | None:
        """Vektor fitur sesuai meta['features']; None jika ada NaN tak tertangani."""
        vec = []
        for name in self.features:
            v = feat.get(name, math.nan)
            v = math.nan if v is None else float(v)
            if math.isnan(v):
                if name in self.impute:
                    v = float(self.impute[name])
                elif not self.allow_nan:
                    return None
            vec.append(v)
        return vec

    def predict(self, feat: dict) -> Prediction | None:
        """Prediksi satu window. None jika fitur tidak lengkap (mis. DHT gagal total)."""
        vec = self.vector(feat)
        if vec is None:
            return None
        import numpy as np

        x = np.asarray([vec], dtype=float)
        proba = self.model.predict_proba(x)[0]
        i = int(np.argmax(proba))
        return Prediction(
            label=self.classes[i],
            confidence=float(proba[i]),
            proba={c: float(p) for c, p in zip(self.classes, proba)},
        )


class Smoother:
    """Hysteresis pada OUTPUT model (bukan pada nilai sensor), SPEC §5.4.

    Label menjadi stabil jika n prediksi berturut-turut berlabel sama dan
    semuanya confidence >= min_conf. update() mengembalikan label stabil
    terakhir (dikirim ulang tiap hop sebagai heartbeat), None sebelum ada.
    """

    def __init__(self, n: int = 2, min_conf: float = 0.60):
        self.n = int(n)
        self.min_conf = float(min_conf)
        self._hist: deque = deque(maxlen=self.n)
        self.stable: str | None = None

    def reset(self) -> None:
        self._hist.clear()
        self.stable = None

    def update(self, pred: Prediction | None) -> str | None:
        # pred None (model tidak bisa memprediksi) memutus rentetan
        if pred is None:
            self._hist.clear()
            return self.stable
        self._hist.append(pred)
        if len(self._hist) == self.n:
            labels = {p.label for p in self._hist}
            if len(labels) == 1 and all(p.confidence >= self.min_conf for p in self._hist):
                self.stable = pred.label
        return self.stable
