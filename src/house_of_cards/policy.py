"""Security, path containment, and digest-bound ActionIntent policy for House of Cards."""

from __future__ import annotations

import hashlib
import json
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class PolicyViolationError(PermissionError):
    """Raised when an operation violates read-only default or path containment policy."""


@dataclass(frozen=True)
class ActionIntent:
    """Digest-bound intent required for any state-mutating or host-installing operation."""

    action: str
    target_path: str
    payload_digest: str
    dry_run: bool = True
    approved_by_flag: bool = False
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )

    @classmethod
    def create(
        cls,
        action: str,
        target_path: str | Path,
        payload: Any,
        *,
        dry_run: bool = True,
        approved_by_flag: bool = False,
    ) -> "ActionIntent":
        canonical = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        digest = hashlib.sha256(canonical).hexdigest()
        return cls(
            action=action,
            target_path=str(target_path),
            payload_digest=digest,
            dry_run=dry_run,
            approved_by_flag=approved_by_flag,
        )

    def verify_digest(self, payload: Any) -> bool:
        canonical = json.dumps(payload, sort_keys=True, default=str).encode("utf-8")
        expected = hashlib.sha256(canonical).hexdigest()
        return self.payload_digest == expected


class PolicyGuard:
    """Enforces read-only defaults, path containment, and digest-bound writes."""

    def __init__(self, workspace_root: str | Path | None = None, read_only: bool = True) -> None:
        self.workspace_root = Path(workspace_root or os.getcwd()).resolve()
        self.read_only = read_only

    def contain_path(self, candidate: str | Path, *, allow_outside_for_explicit_output: bool = False) -> Path:
        """Resolve candidate path and ensure it does not escape workspace_root via traversal."""
        raw = Path(candidate)
        if not raw.is_absolute():
            resolved = (self.workspace_root / raw).resolve()
        else:
            resolved = raw.resolve()

        if allow_outside_for_explicit_output:
            return resolved

        try:
            resolved.relative_to(self.workspace_root)
        except ValueError as exc:
            raise PolicyViolationError(
                f"Path '{candidate}' resolves to '{resolved}', which escapes workspace root '{self.workspace_root}'."
            ) from exc
        return resolved

    def authorize_mutation(self, intent: ActionIntent, payload: Any) -> None:
        """Check whether a mutating ActionIntent is permitted."""
        if intent.dry_run:
            return
        if self.read_only and not intent.approved_by_flag:
            raise PolicyViolationError(
                f"Read-only policy blocks mutation '{intent.action}' on '{intent.target_path}'. "
                "Pass --dry-run to preview or --output/--apply where supported."
            )
        if not intent.verify_digest(payload):
            raise PolicyViolationError(
                f"ActionIntent digest mismatch for '{intent.action}'. Refusing stale or tampered payload."
            )
