"""Deterministic regex/keyword rule evaluation engine for the Index Client."""

from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)
_CAPTURE_REF_RE = re.compile(r"\{cond(\d+):(\d+)\}", re.IGNORECASE)
_YEAR_RE = re.compile(r"\{year\}", re.IGNORECASE)


class RuleMatcher:
    """Evaluates rules from rules.json against extracted PDF text."""

    def match(
        self,
        text: str,
        rules: list[dict[str, Any]],
        *,
        doc_date: str | None = None,
    ) -> dict[str, Any]:
        """Evaluate all enabled rules and return the winning proposal plus all matches."""
        matches: list[dict[str, Any]] = []
        year_str = doc_date[:4] if (doc_date and len(doc_date) >= 4) else ""

        ordered = sorted(
            (r for r in rules if r.get("enabled", True)),
            key=lambda r: (-int(r.get("priority", 100)), str(r.get("id") or "")),
        )

        for rule in ordered:
            evaluated = self._eval_rule(text, rule, year_str)
            if evaluated is None:
                continue
            matches.append(evaluated)
            if rule.get("stop_rules"):
                break

        if not matches:
            return {"matched": False, "best": None, "all_matches": []}

        # Stop-rule wins immediately if present; otherwise highest (condition_count, priority)
        stop_hit = next((m for m in matches if m.get("stop_rules")), None)
        if stop_hit is not None:
            best = stop_hit
        else:
            matches.sort(
                key=lambda m: (m["matched_conditions"], m["priority"]),
                reverse=True,
            )
            best = matches[0]
        return {"matched": True, "best": best, "all_matches": matches}

    def _eval_rule(self, text: str, rule: dict[str, Any], year_str: str) -> dict[str, Any] | None:
        """Check whether all conditions match and no exclude_pattern matches."""
        excludes = rule.get("exclude_patterns") or []
        for ex in excludes:
            if ex and re.search(str(ex), text, re.IGNORECASE | re.MULTILINE):
                return None

        conditions = rule.get("conditions") or []
        if not conditions:
            return None

        cond_matches: list[re.Match[str] | None] = []
        matched_snippets: list[str] = []
        for cond in conditions:
            pat = str(cond.get("pattern") or "")
            is_rx = bool(cond.get("is_regex", True))
            if not pat:
                continue
            rx = pat if is_rx else re.escape(pat)
            try:
                hit = re.search(rx, text, re.IGNORECASE | re.MULTILINE)
            except re.error as exc:
                logger.warning("Ungültige Regex in Regel %s: %s", rule.get("id"), exc)
                return None
            if hit is None:
                return None
            cond_matches.append(hit)
            matched_snippets.append(hit.group(0).strip())

        if not cond_matches:
            return None

        target_rel = self._resolve_placeholders(
            str(rule.get("target_relpath") or ""), cond_matches, year_str
        )
        doc_name = self._resolve_placeholders(str(rule.get("doc_name") or ""), cond_matches, year_str)
        doc_sub = self._resolve_placeholders(
            str(rule.get("doc_sub_name") or ""), cond_matches, year_str
        )
        n_conds = len(cond_matches)
        confidence = min(0.99, round(0.76 + 0.07 * n_conds, 2))

        return {
            "rule_id": rule.get("id"),
            "rule_name": rule.get("name"),
            "origin": rule.get("origin", "xlsm"),
            "priority": int(rule.get("priority", 100)),
            "stop_rules": bool(rule.get("stop_rules", False)),
            "matched_conditions": n_conds,
            "matched_snippets": matched_snippets,
            "target_relpath": target_rel,
            "target_levels": [seg for seg in target_rel.split("/") if seg],
            "doc_name": doc_name,
            "doc_sub_name": doc_sub,
            "tags": list(rule.get("tags") or []),
            "confidence": confidence,
        }

    @staticmethod
    def _resolve_placeholders(
        template: str,
        cond_matches: list[re.Match[str] | None],
        year_str: str,
    ) -> str:
        """Substitute `{condN:G}` capture groups and `{year}` placeholders."""
        if not template:
            return ""

        def _repl_cond(m: re.Match[str]) -> str:
            c_idx = int(m.group(1)) - 1
            g_idx = int(m.group(2))
            if 0 <= c_idx < len(cond_matches) and cond_matches[c_idx] is not None:
                match_obj = cond_matches[c_idx]
                assert match_obj is not None
                try:
                    val = match_obj.group(g_idx)
                    return val.strip() if val else ""
                except IndexError:
                    return ""
            return ""

        resolved = _CAPTURE_REF_RE.sub(_repl_cond, template)
        if year_str:
            resolved = _YEAR_RE.sub(year_str, resolved)
        return resolved.strip()
