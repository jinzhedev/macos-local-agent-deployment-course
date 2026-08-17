"""``.env`` loading for this project, built on python-dotenv.

Conventions (kept from the hand-rolled loader this replaces):

* ``.env`` is discovered by walking up from the current directory (cwd
  first), so scripts run from ``scripts/`` or the repo root both find it.
* Variables already exported in the environment win over the file — shell
  exports are the source of truth and ``.env`` fills the gaps.
* A missing ``.env`` is not an error: ``load_dotenv`` returns an empty
  mapping and leaves ``os.environ`` untouched.

Usage::

    from local_secretary.env import load_dotenv

    load_dotenv()                      # discover ``.env`` from cwd upward
    load_dotenv(Path("config.env"))    # explicit file
    values = load_dotenv()             # inspect what was parsed
"""

from __future__ import annotations

from pathlib import Path

from dotenv import dotenv_values, find_dotenv
from dotenv import load_dotenv as _load_dotenv

__all__ = ["dotenv_values", "find_dotenv", "load_dotenv"]


def load_dotenv(path: str | Path | None = None) -> dict[str, str]:
    """Parse a ``.env`` file into ``os.environ`` without overriding existing vars.

    ``path=None`` discovers ``.env`` by walking up from the current directory.
    Returns the ``KEY: value`` pairs read from the file, or an empty dict if
    the file is missing or holds no entries.
    """
    resolved = find_dotenv(usecwd=True) if path is None else str(path)
    if not resolved or not Path(resolved).is_file():
        return {}
    values = dotenv_values(resolved)
    _load_dotenv(resolved, override=False)
    return values
