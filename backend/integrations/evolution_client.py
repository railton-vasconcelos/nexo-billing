"""Resilient Evolution API client for WhatsApp text dispatch and media download."""

from __future__ import annotations

import base64
import logging
from dataclasses import dataclass
from typing import Any

import httpx

from config.settings import Settings

logger = logging.getLogger(__name__)

# JID dos grupos já achados pelo nome: (url, instância, nome) -> JID.
_GROUP_JID_CACHE: dict[tuple[str, str, str], str] = {}


@dataclass(frozen=True)
class EvolutionSendResult:
    ok: bool
    status_code: int | None = None
    error: str | None = None
    response_body: dict[str, Any] | None = None


class EvolutionClient:
    """Thin, fault-isolated HTTP client compatible with Evolution API v1/v2."""

    def __init__(self, settings: Settings) -> None:
        self.base_url = settings.evolution_api_url.rstrip("/")
        self.api_key = settings.evolution_api_key
        self.instance = settings.evolution_instance_name
        self.timeout = settings.evolution_timeout_seconds

    @property
    def is_configured(self) -> bool:
        return bool(self.base_url and self.api_key and self.instance)

    def _headers(self) -> dict[str, str]:
        return {
            "apikey": self.api_key,
            "Content-Type": "application/json",
        }

    def find_group_jid(self, name: str) -> str | None:
        """JID do grupo cujo nome bate com `name` (sem diferenciar maiúsculas), ou None."""
        wanted = name.strip().casefold()
        if not wanted or not self.is_configured:
            return None
        key = (self.base_url, self.instance, wanted)
        if key in _GROUP_JID_CACHE:
            return _GROUP_JID_CACHE[key]
        url = f"{self.base_url}/group/fetchAllGroups/{self.instance}"
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(url, params={"getParticipants": "false"}, headers=self._headers())
            response.raise_for_status()
            groups = response.json()
        except Exception:
            logger.exception("Evolution fetchAllGroups falhou ao procurar o grupo %r", name)
            return None
        for group in groups if isinstance(groups, list) else []:
            if str(group.get("subject", "")).strip().casefold() == wanted and group.get("id"):
                _GROUP_JID_CACHE[key] = group["id"]
                return group["id"]
        logger.warning("Grupo %r não encontrado na instância %s", name, self.instance)
        return None

    def send_text(self, target: str, text: str) -> EvolutionSendResult:
        """Send a WhatsApp text message to a private number or group JID without raising."""
        if not self.is_configured:
            return EvolutionSendResult(
                ok=False,
                error="Evolution API não configurada no .env (EVOLUTION_API_URL/API_KEY/INSTANCE_NAME).",
            )
        if not target:
            return EvolutionSendResult(ok=False, error="Destino WhatsApp vazio.")

        url = f"{self.base_url}/message/sendText/{self.instance}"
        payload = {
            "number": target,
            "text": text,
            "options": {"delay": 800, "presence": "composing"},
        }
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, json=payload, headers=self._headers())
            if 200 <= response.status_code < 300:
                body = response.json() if response.content else {}
                return EvolutionSendResult(ok=True, status_code=response.status_code, response_body=body)
            error_msg = f"HTTP {response.status_code}: {response.text[:300]}"
            logger.warning("Evolution send_text failed for %s: %s", target, error_msg)
            return EvolutionSendResult(ok=False, status_code=response.status_code, error=error_msg)
        except Exception as exc:
            logger.exception("Evolution send_text exception for %s", target)
            return EvolutionSendResult(ok=False, error=f"Falha de rede Evolution API: {exc}")

    def send_document(
        self,
        target: str,
        file_bytes: bytes,
        filename: str,
        caption: str = "",
        mimetype: str = "application/pdf",
    ) -> EvolutionSendResult:
        """Send a PDF/document attachment via Evolution API v2 /message/sendMedia/{instance}."""
        if not self.is_configured:
            return EvolutionSendResult(
                ok=False,
                error="Evolution API não configurada no .env.",
            )
        if not target or not file_bytes:
            return EvolutionSendResult(ok=False, error="Destino ou arquivo vazio.")

        url = f"{self.base_url}/message/sendMedia/{self.instance}"
        b64_media = base64.b64encode(file_bytes).decode("ascii")
        payload = {
            "number": target,
            "mediatype": "document",
            "mimetype": mimetype,
            "caption": caption,
            "media": b64_media,
            "fileName": filename,
        }
        try:
            with httpx.Client(timeout=max(self.timeout, 30.0)) as client:
                response = client.post(url, json=payload, headers=self._headers())
            if 200 <= response.status_code < 300:
                body = response.json() if response.content else {}
                return EvolutionSendResult(ok=True, status_code=response.status_code, response_body=body)
            error_msg = f"HTTP {response.status_code}: {response.text[:300]}"
            logger.warning("Evolution send_document failed for %s: %s", target, error_msg)
            return EvolutionSendResult(ok=False, status_code=response.status_code, error=error_msg)
        except Exception as exc:
            logger.exception("Evolution send_document exception for %s", target)
            return EvolutionSendResult(ok=False, error=f"Falha de rede Evolution API: {exc}")

    def download_media_bytes(self, message_data: dict[str, Any]) -> bytes | None:
        """Obtain media bytes from inline base64 or Evolution getBase64FromMediaMessage endpoint."""
        inline_b64 = (
            message_data.get("message", {}).get("base64")
            or message_data.get("base64")
        )
        if isinstance(inline_b64, str) and inline_b64.strip():
            return _decode_base64_payload(inline_b64)

        if not self.is_configured:
            logger.warning("Evolution API não configurada para baixar mídia remota.")
            return None

        url = f"{self.base_url}/chat/getBase64FromMediaMessage/{self.instance}"
        payload = {
            "message": {
                "key": message_data.get("key", {}),
                "message": message_data.get("message", {}),
            },
            "convertToMp4": False,
        }
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(url, json=payload, headers=self._headers())
            if 200 <= response.status_code < 300:
                body = response.json()
                b64_str = body.get("base64") or body.get("data", {}).get("base64")
                if isinstance(b64_str, str) and b64_str.strip():
                    return _decode_base64_payload(b64_str)
            logger.warning(
                "Evolution download_media_bytes failed: HTTP %s %s",
                response.status_code,
                response.text[:250],
            )
            return None
        except Exception:
            logger.exception("Evolution download_media_bytes exception")
            return None


def _decode_base64_payload(raw_b64: str) -> bytes | None:
    try:
        cleaned = raw_b64.strip()
        if "," in cleaned and cleaned.startswith("data:"):
            cleaned = cleaned.split(",", 1)[1]
        return base64.b64decode(cleaned)
    except Exception:
        logger.warning("Falha ao decodificar base64 de mídia Pix.")
        return None


def resolve_group_target(settings: Settings, client: Any) -> str:
    """Destino das mensagens de grupo: o grupo pelo nome (EVOLUTION_GROUP_NAME), se houver;
    senão o EVOLUTION_GROUP_JID. Nome sem grupo achado devolve vazio, para não cair em outro chat."""
    name = settings.evolution_group_name.strip()
    if name:
        return client.find_group_jid(name) or ""
    return settings.evolution_group_jid.strip()
