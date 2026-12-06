"""Quality Guardian : contrôles techniques adaptés au type de tâche.

Ces contrôles détectent les réponses manifestement insuffisantes (vides, tronquées, hors format).
Ils ne vérifient PAS la vérité ni l'exactitude complète de la réponse.
"""
import re


def check_response(prompt: str, answer: str, task_type: str, threshold: float = 0.75) -> dict:
    a = (answer or "").strip()
    checks = {
        "non_empty": bool(a),
        "minimum_length": len(a) >= 20,
        "not_error_message": not a.lower().startswith(("error", "erreur", "exception", "i cannot", "je ne peux pas")),
        "not_truncated": not a.endswith(("...", "…", ",")) and a.count("```") % 2 == 0,
    }
    if task_type == "coding":
        checks["contains_code"] = bool(re.search(r"```|\bdef\s|\bfunction\b|\breturn\b|=>|;\s*$|\bSELECT\b", a, re.M | re.I))
    elif task_type == "summarization":
        checks["shorter_than_input"] = len(a) < max(len(prompt), 200)
    elif task_type == "translation":
        checks["differs_from_input"] = a.lower() not in prompt.lower()
    elif task_type == "reasoning":
        checks["explained_steps"] = len(re.findall(r"[.!?](\s|$)", a)) >= 3
    score = sum(checks.values()) / len(checks)
    passed = score >= threshold
    return {
        "score": round(score, 2), "threshold": threshold, "passed": passed,
        "status": "passed" if passed else "needs_escalation", "checks": checks,
        "warning": "Simple technical checks only: they do not verify truth or full relevance.",
    }
