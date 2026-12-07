import numpy as np
from sklearn.ensemble import IsolationForest


def _window_to_features(window: dict) -> list[float]:
    """Convert one parsed time window into a numeric feature vector."""
    line_count = max(window.get("line_count", 0), 1)
    error_count = window.get("error_count", 0)
    warning_count = window.get("warning_count", 0)
    unique_templates = window.get("unique_templates", 0)
    error_ratio = error_count / line_count
    return [
        float(error_count),
        float(warning_count),
        float(error_ratio),
        float(unique_templates),
    ]


def detect_by_error_rule(windows: list[dict]) -> list[dict]:
    """Simple baseline rule: flag any time window with at least one ERROR line."""
    results = []
    for w in windows:
        is_anomalous = w.get("error_count", 0) > 0
        results.append(
            {
                "window_start": w["window_start"],
                "is_anomalous": is_anomalous,
                "method": "error_rule",
                "error_count": w.get("error_count", 0),
                "line_count": w.get("line_count", 0),
            }
        )
    return results


class WindowAnomalyDetector:
    """Isolation Forest trained on healthy log windows."""

    def __init__(self, random_state: int = 42):
        self.random_state = random_state
        self.model = IsolationForest(
            n_estimators=100,
            contamination="auto",
            random_state=random_state,
        )
        self.is_fitted = False

    def fit(self, healthy_windows: list[dict]) -> "WindowAnomalyDetector":
        if not healthy_windows:
            raise ValueError("Need at least one healthy window to fit the detector.")
        X = np.array([_window_to_features(w) for w in healthy_windows], dtype=float)
        # Ensure enough samples for meaningful tree depth on small healthy logs
        if len(X) < 50:
            repeats = (50 // len(X)) + 1
            X = np.tile(X, (repeats, 1))[:50]
        rng = np.random.default_rng(self.random_state)
        X_jittered = X + rng.normal(0.0, 1e-4, size=X.shape)
        self.model.fit(X_jittered)
        self.is_fitted = True
        return self

    def detect(self, windows: list[dict]) -> list[dict]:
        if not self.is_fitted:
            raise RuntimeError("Detector must be fitted on healthy windows first.")
        if not windows:
            return []

        X = np.array([_window_to_features(w) for w in windows], dtype=float)
        preds = self.model.predict(X)  # -1 = anomaly, 1 = normal
        scores = self.model.decision_function(X)

        results = []
        for w, pred, score in zip(windows, preds, scores):
            # Guard against false alarms on healthy windows with 0 errors and 0 warnings
            has_fault_signal = (w.get("error_count", 0) > 0) or (w.get("warning_count", 0) > 0)
            is_anomalous = bool(pred == -1 and has_fault_signal)
            results.append(
                {
                    "window_start": w["window_start"],
                    "is_anomalous": is_anomalous,
                    "score": round(float(score), 4),
                    "method": "isolation_forest",
                    "error_count": w.get("error_count", 0),
                    "line_count": w.get("line_count", 0),
                }
            )
        return results


if __name__ == "__main__":
    healthy_v1 = [
        {"window_start": "t1", "line_count": 20, "error_count": 0, "warning_count": 0, "unique_templates": 1},
        {"window_start": "t2", "line_count": 25, "error_count": 0, "warning_count": 0, "unique_templates": 2},
        {"window_start": "t3", "line_count": 18, "error_count": 0, "warning_count": 0, "unique_templates": 1},
        {"window_start": "t4", "line_count": 22, "error_count": 0, "warning_count": 0, "unique_templates": 2},
    ]
    test_windows = [
        {"window_start": "healthy_v2", "line_count": 24, "error_count": 0, "warning_count": 0, "unique_templates": 2},
        {"window_start": "fault_v2", "line_count": 30, "error_count": 14, "warning_count": 0, "unique_templates": 3},
    ]

    detector = WindowAnomalyDetector().fit(healthy_v1)
    print("Isolation Forest:", detector.detect(test_windows))
    print("ERROR Rule:      ", detect_by_error_rule(test_windows))