"""Group choices made in the web UI, kept in one small JSON file next to config.yaml."""

from __future__ import annotations

import json
import logging
import os
from pathlib import Path

log = logging.getLogger(__name__)


class Assignments:
    """node key -> group id. Keys come from `scene.build_scene` (SceneNode.key)."""

    def __init__(self, path: Path):
        self.path = path
        self.groups: dict[str, str] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            self.groups = {str(k): str(v) for k, v in data.items()}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError) as exc:
            log.warning("Ignoring unreadable %s: %s", path, exc)

    def set(self, key: str, group: str) -> None:
        """An empty group goes back to automatic. Raises OSError if it can't be saved."""
        groups = {k: v for k, v in self.groups.items() if k != key}
        if group:
            groups[key] = group
        temp = self.path.with_suffix(".tmp")
        temp.write_text(json.dumps(groups, indent=2, sort_keys=True), encoding="utf-8")
        os.replace(temp, self.path)
        self.groups = groups
