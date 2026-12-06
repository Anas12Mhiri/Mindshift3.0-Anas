def check_response(prompt: str, answer: str, task_type: str, threshold: float) -> dict:
    # Lightweight sanity checks only. This does not establish factual correctness.
    checks = {
        "non_empty": bool(answer and answer.strip()),
        "minimum_length": len(answer.strip()) >= 20,
        "not_error_message": not answer.strip().lower().startswith(("error:", "erreur:", "exception:"))
    }
    score = sum(checks.values()) / len(checks)
    passed = score >= threshold
    return {
        "score": round(score, 2),
        "threshold": threshold,
        "passed": passed,
        "status": "passed" if passed else "needs_review",
        "checks": checks,
        "warning": "Contrôles techniques simples uniquement : ils ne vérifient pas la vérité ni la pertinence complète de la réponse."
    }
