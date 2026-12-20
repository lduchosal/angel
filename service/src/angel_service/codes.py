"""Every code the service may give: §10.3 and §10.4 (R-API-6)."""

# §10.3: errors answered over HTTP, with their status.
HTTP_STATUS = {
    "invalid_request": 400,
    "invalid_extra_vars": 400,
    "not_authenticated": 401,
    "signature_invalid": 401,
    "origin_invalid": 403,
    "unknown_agent": 403,
    "template_denied": 403,
    "not_found": 404,
    "template_not_found": 404,
    "repository_not_found": 404,
    "branch_not_found": 404,
    "branch_moved": 409,
    "not_pending": 409,
    "payload_mismatch": 409,
    "merge_conflict": 409,
    "nothing_to_merge": 409,
    "override_not_allowed": 409,
    "template_ambiguous": 409,
    "template_unsupported": 409,
    "no_output": 409,
    "body_too_large": 413,
    "diff_too_large": 413,
    "too_many_pending": 429,
    "too_many_attempts": 429,
    "svn_error": 502,
    "semaphore_error": 502,
}

# §10.4: codes found only in the error or the warnings of a request.
RESULT_ONLY = frozenset(
    {
        "prepare_timeout",
        "interrupted",
        "duplicate_pending",
        "source_changed",
        "task_rejected",
        "params_mismatch",
        "task_failed",
        "task_stopped",
        "trunk_moved",
        "dispatch_unconfirmed",
        "commit_unconfirmed",
        "follow_timeout",
        "revision_mismatch",
    }
)
