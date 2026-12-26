"""Live multi-level target folder scanner and safe subfolder creator."""

from __future__ import annotations

import logging
import os
import re
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)
_INVALID_SEG_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


class FolderTreeService:
    """Scans `target_root` up to `max_depth` and safely creates multi-level subfolders."""

    def scan(
        self,
        target_root: str | Path,
        *,
        max_depth: int = 4,
        excluded_folders: list[str] | tuple[str, ...] = (),
    ) -> dict[str, Any]:
        """Return nested folder tree and flat relative path list up to `max_depth`."""
        root = Path(target_root).expanduser()
        if not root.exists() or not root.is_dir():
            return {
                "target_root": str(root),
                "exists": False,
                "max_depth": max_depth,
                "tree": [],
                "paths": [],
            }

        excluded_lower = {f.strip().lower() for f in excluded_folders if f.strip()}
        paths: list[str] = []
        tree = self._walk_dir(root, root, 1, max_depth, excluded_lower, paths)
        return {
            "target_root": str(root),
            "exists": True,
            "max_depth": max_depth,
            "count": len(paths),
            "tree": tree,
            "paths": paths,
        }

    def create_subfolder(self, target_root: str | Path, relpath: str) -> dict[str, Any]:
        """Safely create a multi-level subfolder strictly inside `target_root`."""
        root = Path(target_root).expanduser().resolve()
        if not root.exists() or not root.is_dir():
            raise FileNotFoundError(f"Ziel-Basisordner existiert nicht: {root}")

        cleaned = relpath.strip().replace("\\", "/").strip("/")
        if not cleaned:
            raise ValueError("Ordnerpfad darf nicht leer sein")

        segments = [seg.strip() for seg in cleaned.split("/") if seg.strip()]
        if not segments:
            raise ValueError("Ordnerpfad enthält keine gültigen Segmente")
        for seg in segments:
            if seg in (".", "..") or _INVALID_SEG_CHARS.search(seg):
                raise ValueError(f"Ungültiger Ordnername: '{seg}'")

        candidate = (root / Path(*segments)).resolve()
        if not self._is_within(candidate, root):
            raise ValueError("Ordnerpfad verlässt den erlaubten Ziel-Basisordner")

        already_exists = candidate.exists()
        candidate.mkdir(parents=True, exist_ok=True)
        norm_rel = "/".join(segments)
        logger.info("Zielordner bereitgestellt: %s (created=%s)", candidate, not already_exists)
        return {
            "ok": True,
            "created": not already_exists,
            "relpath": norm_rel,
            "levels": segments,
            "fullpath": str(candidate),
        }

    def resolve_safe_target_dir(self, target_root: str | Path, relpath: str) -> Path:
        """Resolve and validate a relative target folder inside `target_root`."""
        root = Path(target_root).expanduser().resolve()
        cleaned = relpath.strip().replace("\\", "/").strip("/")
        if not cleaned:
            raise ValueError("Zielordner ('target_relpath') darf nicht leer sein")
        segments = [seg.strip() for seg in cleaned.split("/") if seg.strip()]
        for seg in segments:
            if seg in (".", "..") or _INVALID_SEG_CHARS.search(seg):
                raise ValueError(f"Ungültiges Pfadsegment: '{seg}'")
        candidate = (root / Path(*segments)).resolve()
        if not self._is_within(candidate, root):
            raise ValueError("Zielordner verlässt den erlaubten Ziel-Basisordner")
        return candidate

    def _walk_dir(
        self,
        root: Path,
        current: Path,
        depth: int,
        max_depth: int,
        excluded_lower: set[str],
        paths_acc: list[str],
    ) -> list[dict[str, Any]]:
        """Recursively build folder tree nodes up to `max_depth`."""
        nodes: list[dict[str, Any]] = []
        try:
            entries = sorted(os.scandir(current), key=lambda e: e.name.lower())
        except OSError as exc:
            logger.debug("Ordner nicht lesbar (%s): %s", current, exc)
            return nodes

        for entry in entries:
            if not entry.is_dir(follow_symlinks=False):
                continue
            name = entry.name
            if name.startswith("."):
                continue
            if depth == 1 and name.lower() in excluded_lower:
                continue
            entry_path = Path(entry.path)
            rel = entry_path.relative_to(root).as_posix()
            paths_acc.append(rel)
            children: list[dict[str, Any]] = []
            if depth < max_depth:
                children = self._walk_dir(
                    root, entry_path, depth + 1, max_depth, excluded_lower, paths_acc
                )
            nodes.append({"name": name, "relpath": rel, "depth": depth, "children": children})
        return nodes

    @staticmethod
    def _is_within(candidate: Path, root: Path) -> bool:
        """Return True if `candidate` is strictly inside `root`."""
        try:
            candidate.relative_to(root)
            return candidate != root
        except ValueError:
            return False
