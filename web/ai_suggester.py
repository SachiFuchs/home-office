"""On-demand AI document classification suggester (configurable model, keystore & prompt)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sys
from typing import Any

from core.index_client.index_config_store import (
    DEFAULT_AI_PROMPT_TEMPLATE,
    DEFAULT_AI_SYSTEM_INSTRUCTION,
)
from web.windows_keystore import KeystoreError, read_windows_credential

logger = logging.getLogger(__name__)
_JSON_BLOCK_RE = re.compile(r"\{.*\}", re.DOTALL)


class AiDocumentSuggester:
    """Produces structured folder, filename & metadata suggestions via Gemini API on demand."""

    def __init__(self) -> None:
        """Initialize an in-memory cache keyed by (sha256, model, prompt_hash)."""
        self._cache: dict[tuple[str, str, str], dict[str, Any]] = {}

    def clear_cache(self) -> None:
        """Clear cached AI suggestions after config, note, or history updates."""
        self._cache.clear()

    def suggest(
        self,
        *,
        sha256: str,
        filename: str,
        text: str,
        available_folders: list[str],
        default_date: str | None = None,
        model: str = "gemini-helium",
        keystore_name: str = "home-office-gemini",
        system_instruction: str | None = None,
        prompt_template: str | None = None,
        ai_notes: list[str] | None = None,
        similar_examples: list[dict[str, Any]] | None = None,
        correction_examples: list[dict[str, Any]] | None = None,
        force_refresh: bool = False,
    ) -> dict[str, Any]:
        """Request a structured AI suggestion explicitly triggered by the user."""
        active_model = (model or "gemini-helium").strip()
        sys_inst = (system_instruction or DEFAULT_AI_SYSTEM_INSTRUCTION).strip()
        tmpl = (prompt_template or DEFAULT_AI_PROMPT_TEMPLATE).strip()
        notes = [str(n).strip() for n in (ai_notes or []) if str(n).strip()]
        corrections = list(correction_examples or [])
        similars = list(similar_examples or [])
        learning_context = self.build_learning_context(notes, corrections, similars)
        prompt = self.render_prompt(
            tmpl,
            filename,
            text,
            available_folders,
            default_date,
            learning_context=learning_context,
        )
        prompt_hash = hashlib.sha256(f"{sys_inst}\n{prompt}".encode()).hexdigest()[:12]
        cache_key = (sha256, active_model, prompt_hash)
        learning_stats = {
            "folders_count": min(len(available_folders), 1500),
            "notes_count": len(notes),
            "corrections_count": len(corrections),
            "similar_count": len(similars),
        }

        if not force_refresh and cache_key in self._cache:
            cached = dict(self._cache[cache_key])
            cached["cached"] = True
            return cached

        api_key = self._resolve_api_key(keystore_name)
        if not api_key:
            return {
                "ok": False,
                "configured": False,
                "model": active_model,
                "prompt_preview": prompt[:600],
                "message": (
                    "Kein Gemini API-Key konfiguriert. Setze GEMINI_API_KEY oder lege den Eintrag "
                    f"'{keystore_name}' in der Windows-Anmeldeinformationsverwaltung an."
                ),
                "suggestion": None,
            }

        try:
            from google import genai
            from google.genai import errors as genai_errors
        except ImportError:
            return {
                "ok": False,
                "configured": False,
                "model": active_model,
                "prompt_preview": prompt[:600],
                "message": (
                    "Das Paket 'google-genai' ist in dieser Python-Umgebung nicht installiert "
                    f'(Installation via: "{sys.executable}" -m pip install -U google-genai).'
                ),
                "suggestion": None,
            }

        try:
            client = genai.Client(api_key=api_key)
            interaction = client.interactions.create(
                model=active_model,
                system_instruction=sys_inst,
                input=prompt,
                store=False,
            )
            raw_text = str(interaction.output_text or "").strip()
            parsed = self._parse_json(raw_text)
        except (
            genai_errors.APIError,
            genai_errors.ContinuationInterruptedError,
            OSError,
            RuntimeError,
            ValueError,
            TypeError,
            json.JSONDecodeError,
        ) as exc:
            logger.warning("KI-Vorschlag fehlgeschlagen: %s", exc)
            return {
                "ok": False,
                "configured": True,
                "model": active_model,
                "message": f"KI-Anfrage fehlgeschlagen: {exc}",
                "suggestion": None,
            }

        target_rel = str(parsed.get("target_relpath") or "").strip().replace("\\", "/").strip("/")
        extracted_meta = parsed.get("extracted_metadata")
        suggestion = {
            "source": "ai",
            "model": active_model,
            "target_relpath": target_rel,
            "target_levels": [s for s in target_rel.split("/") if s],
            "doc_date": parsed.get("doc_date") or default_date,
            "doc_name": str(parsed.get("doc_name") or "").strip(),
            "doc_sub_name": str(parsed.get("doc_sub_name") or "").strip(),
            "tags": [str(t).strip() for t in (parsed.get("tags") or []) if str(t).strip()],
            "confidence": float(parsed.get("confidence", 0.85)),
            "reason": str(parsed.get("reason") or "KI-Klassifizierung").strip(),
            "extracted_metadata": extracted_meta if isinstance(extracted_meta, dict) else None,
        }
        result = {
            "ok": True,
            "configured": True,
            "cached": False,
            "model": active_model,
            "learning_stats": learning_stats,
            "suggestion": suggestion,
        }
        self._cache[cache_key] = result
        return result

    @staticmethod
    def build_learning_context(
        ai_notes: list[str],
        correction_examples: list[dict[str, Any]],
        similar_examples: list[dict[str, Any]],
    ) -> str:
        """Build a concise German few-shot & user-rules block for the AI prompt."""
        blocks: list[str] = []
        if ai_notes:
            note_lines = "\n".join(f"- {note}" for note in ai_notes[:40])
            blocks.append(f"Persönliche Ablage-Hinweise des Nutzers (strikt beachten!):\n{note_lines}")

        if correction_examples:
            corr_lines: list[str] = []
            for rec in correction_examples[:6]:
                fb = rec.get("ai_feedback") or {}
                meta = rec.get("extracted_metadata") or {}
                sender = str(meta.get("sender") or "").strip()
                wrong = str(fb.get("suggested_target_relpath") or "unbekannt")
                right = str(rec.get("target_relpath") or "")
                name_part = " / ".join(
                    p for p in (str(rec.get("doc_name") or ""), str(rec.get("doc_sub_name") or "")) if p
                )
                hint = sender or str(rec.get("text_excerpt") or "").replace("\n", " ")[:90]
                corr_lines.append(
                    f"- Dokument ({hint}): KI-Vorschlag '{wrong}' war FALSCH -> "
                    f"RICHTIG ist Ordner '{right}'" + (f" (Name: {name_part})" if name_part else "")
                )
            blocks.append("Frühere Korrekturen des Nutzers (daraus lernen!):\n" + "\n".join(corr_lines))

        if similar_examples:
            sim_lines: list[str] = []
            for sim in similar_examples[:5]:
                meta = sim.get("extracted_metadata") or {}
                sender = str(meta.get("sender") or "").strip()
                excerpt = str(sim.get("text_excerpt") or "").replace("\n", " ")[:100]
                label = sender or excerpt or str(sim.get("reference_filename") or "")
                name_part = " / ".join(
                    p for p in (str(sim.get("doc_name") or ""), str(sim.get("doc_sub_name") or "")) if p
                )
                pct = round(float(sim.get("confidence") or 0) * 100)
                sim_lines.append(
                    f"- Ähnlich ({pct} %, {label}) -> Ordner '{sim.get('target_relpath')}'"
                    + (f", Name: {name_part}" if name_part else "")
                )
            blocks.append(
                "Ähnliche bereits korrekt abgelegte Dokumente (als Vorbild nutzen):\n"
                + "\n".join(sim_lines)
            )

        return ("\n\n".join(blocks) + "\n\n") if blocks else ""

    @staticmethod
    def render_prompt(
        template: str,
        filename: str,
        text: str,
        available_folders: list[str],
        default_date: str | None,
        *,
        learning_context: str = "",
    ) -> str:
        """Render configurable prompt template safely with document placeholders."""
        folder_sample = "\n".join(f"- {p}" for p in available_folders[:1500])
        values = {
            "filename": filename,
            "default_date": default_date or "unbekannt",
            "folders": folder_sample,
            "learning_context": learning_context,
            "text_excerpt": text[:3500],
        }
        has_learning_placeholder = "{learning_context}" in template
        try:
            rendered = template.format(**values)
        except (KeyError, ValueError):
            rendered = template
            for k, v in values.items():
                rendered = rendered.replace("{" + k + "}", v)
        if learning_context and not has_learning_placeholder:
            marker = "Textauszug"
            if marker in rendered:
                rendered = rendered.replace(marker, f"{learning_context}{marker}", 1)
            else:
                rendered = f"{learning_context}{rendered}"
        return rendered

    @staticmethod
    def _resolve_api_key(keystore_name: str) -> str | None:
        """Resolve Gemini API key from env var or Windows Credential Manager."""
        for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
            val = os.environ.get(env_name, "").strip()
            if val:
                return val
        if keystore_name:
            try:
                creds = read_windows_credential(keystore_name)
                if creds.password:
                    return creds.password.strip()
            except KeystoreError:
                return None
        return None

    @staticmethod
    def _parse_json(raw_text: str) -> dict[str, Any]:
        """Extract and parse a JSON object from model output."""
        match = _JSON_BLOCK_RE.search(raw_text)
        if not match:
            raise ValueError("Kein JSON-Objekt in der KI-Antwort gefunden")
        data = json.loads(match.group(0))
        if not isinstance(data, dict):
            raise TypeError("KI-Antwort ist kein JSON-Objekt")
        return data
