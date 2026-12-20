"""The log of a task, as an agent reads it (R-API-2)."""

import re

from angel_service.web.display import as_dict, as_list

CHUNK_BYTES = 64 * 1024
# CSI and OSC sequences, then any other escape of two characters.
ANSI = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]|\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b[@-_]"
)


def log_text(lines: object) -> str:
    """The text of the output of a task, without ANSI sequences.

    Args:
        lines: the list of ``{id, task_id, time, output, stage_id}`` of
            Semaphore (annex B).

    Returns:
        One line of text per entry, each ended by a newline.
    """
    texts = (as_dict(line).get("output") for line in as_list(lines))
    return "".join(ANSI.sub("", text) + "\n" for text in texts if isinstance(text, str))


def chunk(text: str, offset: int) -> str:
    """The text from ``offset``, 64 KiB of UTF-8 at most.

    Args:
        text: the whole log.
        offset: in characters, as next_offset gave it.

    Returns:
        The piece, never cut inside a character.
    """
    piece = text[offset : offset + CHUNK_BYTES]
    return piece.encode("utf-8")[:CHUNK_BYTES].decode("utf-8", errors="ignore")
