"""What is sent to Semaphore, and how its answers are compared (§6.3)."""

from angel_service.signature.canonical import canonical_bytes
from angel_service.web.display import as_dict

JsonObject = dict[str, object]


def changed_fields(signed: object, current: object, prefix: str = "") -> list[str]:
    """The fields of the payload that differ, by their dotted path.

    Args:
        signed: the payload signed, or one of its parts.
        current: the payload rebuilt from the sources now, or the same part.
        prefix: the path of these parts.

    Returns:
        The paths, sorted; empty when both are equal.
    """
    if isinstance(signed, dict) and isinstance(current, dict):
        changed = []
        for key in sorted(set(signed) | set(current)):
            path = f"{prefix}.{key}" if prefix else str(key)
            if key not in signed or key not in current:
                changed.append(path)
            else:
                changed += changed_fields(signed[key], current[key], path)
        return changed
    return [] if signed == current else [prefix or "payload"]


def task_params(payload: JsonObject) -> JsonObject:
    """The params of the task: only what the request sets (R-RUN-5, R-RUN-6).

    Args:
        payload: the payload signed.

    Returns:
        limit, tags and skip_tags when not empty; dry_run and diff when true.
    """
    asked = as_dict(payload["params"])
    params: JsonObject = {}
    for name in ("limit", "tags", "skip_tags"):
        if asked[name]:
            params[name] = asked[name]
    if asked["check"]:
        params["dry_run"] = True
    if asked["diff"]:
        params["diff"] = True
    return params


def task_body(request_id: str, payload: JsonObject) -> JsonObject:
    """The body of the POST that creates the task (§6.3, step 3).

    Args:
        request_id: the request, named in the message (R-REC-2).
        payload: the payload signed.

    Returns:
        template_id, message, params, and environment when extra_vars is not
        empty.
    """
    template = as_dict(payload["template"])
    body: JsonObject = {
        "template_id": template["id"],
        "message": f"angel {request_id}",
        "params": task_params(payload),
    }
    if payload["extra_vars"]:
        body["environment"] = canonical_bytes(payload["extra_vars"]).decode("utf-8")
    return body


def _meaningful(params: object) -> object:
    """Params without their empty values, which Semaphore may add or drop.

    Args:
        params: the params of a task.

    Returns:
        The same, without empty lists, false, null or empty strings.
    """
    if not isinstance(params, dict):
        return params
    return {
        key: value
        for key, value in params.items()
        if value not in ([], False, None, "")
    }


def same_task(task: JsonObject, body: JsonObject) -> bool:
    """Whether the task read back is the one asked (§6.3, step 5).

    Args:
        task: the task, as Semaphore gives it.
        body: the body of the POST.

    Returns:
        True when template_id and params match.
    """
    return task.get("template_id") == body["template_id"] and _meaningful(
        task.get("params")
    ) == _meaningful(body["params"])
