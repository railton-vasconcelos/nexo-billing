"""100% local Pix receipt extraction (text, PDF via pypdf/pdftoppm, image via RapidOCR)."""

from __future__ import annotations

import io
import logging
import re
import subprocess
import tempfile
from decimal import Decimal
from pathlib import Path
from typing import Any

from pypdf import PdfReader

from backend.domain.billing import quantize_money
from backend.domain.pix_validator import PixReceiptData, normalize_text

logger = logging.getLogger(__name__)

_ocr_engine: Any = None
_ocr_load_attempted = False

# Strong indicators of completed Pix receipt
PIX_POSITIVE_KEYWORDS = (
    "pix",
    "transferencia pix",
    "comprovante de transferencia",
    "comprovante pix",
    "chave pix",
    "id da transacao",
    "endtoend",
    "end-to-end",
)

# Indicators that MUST disqualify auto-approval (scheduled, failed, cancelled, boleto)
PIX_DISQUALIFY_KEYWORDS = (
    "agendado",
    "agendamento",
    "transferencia agendada",
    "pix agendado",
    "pagamento agendado",
    "cancelado",
    "cancelada",
    "estornado",
    "estornada",
    "falha na transacao",
    "nao concluido",
    "nao concluida",
    "nao realizado",
    "em processamento",
    "pendente de aprovacao",
)

# Palavras de cobrança. Comprovante de quem pagou por QR/copia e cola também as traz, então
# só desclassificam quando não há ID de transação.
PIX_CHARGE_KEYWORDS = (
    "boleto bancario",
    "linha digitavel",
    "qr code",
    "qrcode",
    "copia e cola",
    "pix copia",
    "escaneie",
    "leia o codigo",
    "expira em",
    "aguardando pagamento",
    "pague com pix",
)

KNOWN_INSTITUTIONS = (
    "nu pagamentos",
    "nubank",
    "banco inter",
    "inter s.a",
    "itau unibanco",
    "itau",
    "banco do brasil",
    "bradesco",
    "santander",
    "caixa economica",
    "caixa",
    "c6 bank",
    "banco c6",
    "mercado pago",
    "picpay",
    "pagseguro",
    "pagbank",
    "banco pan",
    "btg pactual",
    "sicredi",
    "sicoob",
    "banco original",
    "stone",
    "xp investimentos",
    "banrisul",
    "banco do nordeste",
    "bnb",
    "neon",
    "will bank",
)

E2E_RE = re.compile(r"\b(E\d{8}\d{12}[A-Za-z0-9]{10,15})\b", re.IGNORECASE)
BRL_AMOUNT_RE = re.compile(r"R\$\s*(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})")
BRL_SUPERSCRIPT_RE = re.compile(r"R\$\s*(\d{3,8})\b")
GENERIC_AMOUNT_LINE_RE = re.compile(
    r"(?:valor(?:\s+da\s+transfer[eê]ncia|\s+do\s+pix|\s+pago|\s+enviado)?)\s*[:\-]?\s*(?:R\$\s*)?(\d{1,3}(?:\.\d{3})*,\d{2}|\d+,\d{2})",
    re.IGNORECASE,
)
CPF_CNPJ_RE = re.compile(
    r"(\*{2,3}\.?\d{3}\.?\d{3}-?\*{2}|\d{3}\.\d{3}\.\d{3}-\d{2}|\d{2}\.\d{3}\.\d{3}/\d{4}-\d{2})"
)
EMAIL_KEY_RE = re.compile(r"\b([a-zA-Z0-9._%+\-]+@[a-zA-Z0-9.\-]+\.[a-zA-Z]{2,})\b")
UUID_KEY_RE = re.compile(
    r"\b([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\b", re.IGNORECASE
)
ACCOUNT_RE = re.compile(
    r"(?:ag[eê]ncia\s*[:\-]?\s*([0-9\-]+))?.*?(?:conta(?:\s+corrente|\s+poupan[cç]a|\s+pagamento)?\s*[:\-]?\s*([0-9\-xX]+))",
    re.IGNORECASE,
)


def _get_local_ocr():
    """Lazy-load RapidOCR (ONNX CPU, ~50MB, 100% local)."""
    global _ocr_engine, _ocr_load_attempted
    if _ocr_load_attempted:
        return _ocr_engine
    _ocr_load_attempted = True
    try:
        from rapidocr_onnxruntime import RapidOCR

        _ocr_engine = RapidOCR()
    except Exception:
        logger.exception("RapidOCR indisponível; imagens cairão para análise manual.")
        _ocr_engine = None
    return _ocr_engine


def extract_text_from_image_bytes(image_bytes: bytes) -> tuple[str, float]:
    """Run 100% local CPU OCR on image bytes, returning (raw_text, avg_confidence)."""
    if not image_bytes:
        return "", 0.0
    ocr = _get_local_ocr()
    if ocr is None:
        return "", 0.0
    try:
        from PIL import Image

        with Image.open(io.BytesIO(image_bytes)) as img:
            rgb = img.convert("RGB")
            buf = io.BytesIO()
            rgb.save(buf, format="PNG")
            png_bytes = buf.getvalue()

        result, _ = ocr(png_bytes)
        if not result:
            return "", 0.0
        lines: list[str] = []
        scores: list[float] = []
        for item in result:
            if len(item) >= 3:
                text = str(item[1]).strip()
                score = float(item[2]) if item[2] is not None else 0.0
                if text:
                    lines.append(text)
                    scores.append(score)
        avg_conf = sum(scores) / len(scores) if scores else 0.0
        return "\n".join(lines), round(avg_conf, 3)
    except Exception:
        logger.exception("Erro ao executar OCR local na imagem de comprovante Pix.")
        return "", 0.0


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> tuple[str, float]:
    """Extract text locally from PDF via pypdf; fallback to pdftoppm + RapidOCR for scanned PDFs."""
    if not pdf_bytes:
        return "", 0.0
    text_parts: list[str] = []
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        for page in reader.pages[:3]:
            extracted = page.extract_text() or ""
            if extracted.strip():
                text_parts.append(extracted.strip())
    except Exception:
        logger.exception("Falha ao ler texto nativo do PDF via pypdf.")

    joined = "\n".join(text_parts).strip()
    if len(normalize_text(joined)) >= 30:
        return joined, 1.0

    # Fallback para PDF escaneado (sem camada de texto): renderiza página 1 com pdftoppm e roda RapidOCR
    try:
        with tempfile.TemporaryDirectory() as tmpdir:
            pdf_path = Path(tmpdir) / "receipt.pdf"
            out_prefix = Path(tmpdir) / "page"
            pdf_path.write_bytes(pdf_bytes)
            proc = subprocess.run(
                ["pdftoppm", "-png", "-r", "200", "-f", "1", "-l", "1", str(pdf_path), str(out_prefix)],
                capture_output=True,
                timeout=20,
                check=False,
            )
            if proc.returncode == 0:
                png_candidates = sorted(Path(tmpdir).glob("page*.png"))
                if png_candidates:
                    return extract_text_from_image_bytes(png_candidates[0].read_bytes())
    except Exception:
        logger.exception("Falha no fallback pdftoppm + OCR para PDF escaneado.")

    return joined, 0.3 if joined else 0.0


def _parse_brl_decimal(raw_number: str) -> Decimal | None:
    try:
        normalized = raw_number.strip().replace(".", "").replace(",", ".")
        return quantize_money(Decimal(normalized))
    except Exception:
        return None


def _split_sections(lines: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Separate receipt lines into (header_lines, recipient_section, payer_section).

    Prevents confusing payer bank/name/account with recipient bank/name/account.
    """
    recipient_markers = (
        "destino",
        "dados do recebedor",
        "recebedor",
        "quem recebeu",
        "para quem",
        "favorecido",
        "beneficiario",
        "para:",
        "para",
        "destinatario",
    )
    payer_markers = (
        "origem",
        "dados do pagador",
        "pagador",
        "quem pagou",
        "de quem",
        "remetente",
        "de:",
        "de",
    )

    header: list[str] = []
    recipient: list[str] = []
    payer: list[str] = []
    current = "header"

    for raw_line in lines:
        norm = normalize_text(raw_line)
        if not norm:
            continue

        is_recipient_header = any(
            norm == m or norm.startswith(m + " ") or norm.startswith(m + ":")
            for m in recipient_markers
        )
        is_payer_header = any(
            norm == m or norm.startswith(m + " ") or norm.startswith(m + ":")
            for m in payer_markers
        )

        # Avoid matching "Comprovante de transferencia" as "de"
        if norm.startswith("comprovante de") or norm.startswith("transferencia de"):
            is_payer_header = False

        if is_recipient_header and not is_payer_header:
            current = "recipient"
            recipient.append(raw_line)
            continue
        if is_payer_header and not is_recipient_header:
            current = "payer"
            payer.append(raw_line)
            continue

        if current == "recipient":
            recipient.append(raw_line)
        elif current == "payer":
            payer.append(raw_line)
        else:
            header.append(raw_line)

    return header, recipient, payer


def _extract_labeled_value(lines: list[str], labels: tuple[str, ...]) -> str | None:
    """Find value on the same line (`Label: Value`) or on the immediately following line."""
    for idx, line in enumerate(lines):
        stripped = line.strip()
        norm = normalize_text(stripped)
        for label in labels:
            # Same line with separator
            pattern = re.compile(rf"^{re.escape(label)}\s*[:\-]\s*(.+)$", re.IGNORECASE)
            match = pattern.match(stripped)
            if match:
                val = match.group(1).strip()
                if val:
                    return val
            # Normalized same-line check (handles accents)
            norm_label = normalize_text(label)
            if norm == norm_label and idx + 1 < len(lines):
                next_val = lines[idx + 1].strip()
                if next_val and not _looks_like_section_label(next_val):
                    return next_val
            if norm.startswith(norm_label + ":") or norm.startswith(norm_label + " "):
                # Try slicing after colon first
                if ":" in stripped:
                    after = stripped.split(":", 1)[1].strip()
                    if after:
                        return after
    return None


def _looks_like_section_label(line: str) -> bool:
    norm = normalize_text(line)
    return norm in {
        "nome",
        "cpf",
        "cnpj",
        "cpf/cnpj",
        "instituicao",
        "banco",
        "agencia",
        "conta",
        "chave",
        "chave pix",
        "origem",
        "destino",
        "pagador",
        "recebedor",
        "valor",
    }


def _find_institution(lines: list[str]) -> str | None:
    labeled = _extract_labeled_value(lines, ("instituição", "instituicao", "banco", "psp"))
    if labeled:
        return labeled
    # When a receipt lists Origin -> Destination sequentially (e.g. Mercado Pago -> PicPay),
    # prefer the last matched institution before transaction-ID/footer lines.
    found: str | None = None
    for line in lines:
        norm_line = normalize_text(line)
        compact_line = norm_line.replace(" ", "")
        if any(
            stop in compact_line
            for stop in ("idtransacao", "iddetransacao", "transacaodo", "atendimentoaocliente", "ouvidoria")
        ):
            if found:
                break
        for inst in KNOWN_INSTITUTIONS:
            inst_compact = inst.replace(" ", "")
            if inst in norm_line or (len(inst_compact) >= 5 and inst_compact in compact_line):
                found = inst
    return found


def _find_key(lines: list[str]) -> str | None:
    labeled = _extract_labeled_value(lines, ("chave pix", "chave utilizada", "chave"))
    if labeled:
        return labeled
    joined = "\n".join(lines)
    email_match = EMAIL_KEY_RE.search(joined)
    if email_match:
        return email_match.group(1)
    uuid_match = UUID_KEY_RE.search(joined)
    if uuid_match:
        return uuid_match.group(1)
    return None


def _find_account(lines: list[str]) -> str | None:
    agencia = _extract_labeled_value(lines, ("agência", "agencia"))
    conta = _extract_labeled_value(
        lines, ("conta", "conta corrente", "conta poupança", "conta poupanca", "conta pagamento")
    )
    if agencia and conta:
        return f"Ag {agencia} / Conta {conta}"
    if conta:
        return f"Conta {conta}"
    if agencia:
        return f"Ag {agencia}"
    joined = " ".join(lines)
    match = ACCOUNT_RE.search(joined)
    if match:
        ag, cc = match.group(1), match.group(2)
        parts = []
        if ag:
            parts.append(f"Ag {ag}")
        if cc:
            parts.append(f"Conta {cc}")
        if parts:
            return " / ".join(parts)
    return None


def _find_amount(raw_text: str, lines: list[str]) -> Decimal | None:
    labeled = GENERIC_AMOUNT_LINE_RE.search(raw_text)
    if labeled:
        parsed = _parse_brl_decimal(labeled.group(1))
        if parsed is not None:
            return parsed

    # Check line right after "Valor"
    for idx, line in enumerate(lines):
        if normalize_text(line) in ("valor", "valor da transferencia", "valor do pix", "valor pago"):
            if idx + 1 < len(lines):
                m = BRL_AMOUNT_RE.search(lines[idx + 1])
                if m:
                    parsed = _parse_brl_decimal(m.group(1))
                    if parsed is not None:
                        return parsed

    # Fallback: first explicit R$ value in the document
    brl_match = BRL_AMOUNT_RE.search(raw_text)
    if brl_match:
        return _parse_brl_decimal(brl_match.group(1))

    # Fallback for apps like Mercado Pago where cents are superscripted (e.g. "R$25753" -> 257.53)
    sup_match = BRL_SUPERSCRIPT_RE.search(raw_text)
    if sup_match:
        digits = sup_match.group(1)
        return quantize_money(Decimal(f"{digits[:-2]}.{digits[-2:]}"))
    return None


def parse_pix_text(raw_text: str, extraction_confidence: float = 1.0) -> PixReceiptData:
    """Parse raw text (from WhatsApp text, PDF, or local OCR) into structured PixReceiptData."""
    cleaned_text = (raw_text or "").strip()
    norm_full = normalize_text(cleaned_text)
    lines = [line.strip() for line in cleaned_text.splitlines() if line.strip()]

    e2e_match = E2E_RE.search(cleaned_text)
    completed = bool(e2e_match) or "id da transacao" in norm_full or "id de transacao" in norm_full
    is_disqualified = any(kw in norm_full for kw in PIX_DISQUALIFY_KEYWORDS) or (
        not completed and any(kw in norm_full for kw in PIX_CHARGE_KEYWORDS)
    )
    transaction_id = e2e_match.group(1) if e2e_match else _extract_labeled_value(
        lines, ("id da transação", "id da transacao", "código da transação", "endtoend", "identificador")
    )

    has_pix_signal = any(kw in norm_full for kw in PIX_POSITIVE_KEYWORDS) or bool(e2e_match)
    amount = _find_amount(cleaned_text, lines)

    header_lines, recipient_lines, payer_lines = _split_sections(lines)
    # When receipt has no explicit Destino/Origem split, search recipient labels across full text
    recipient_scope = recipient_lines if recipient_lines else lines

    recipient_name = _extract_labeled_value(
        recipient_scope,
        (
            "nome do recebedor",
            "recebedor",
            "favorecido",
            "beneficiário",
            "beneficiario",
            "para",
            "destinatário",
            "destinatario",
            "nome",
        ),
    )
    # Guard: if the line matched "Para" section header itself with no value, check next line
    if not recipient_name and recipient_lines:
        for line in recipient_lines[1:3]:
            if not _looks_like_section_label(line) and not CPF_CNPJ_RE.search(line) and "R$" not in line:
                if ":" not in line:
                    recipient_name = line
                    break

    # Fallback for layouts like Mercado Pago where recipient name sits right below the R$ amount line
    if not recipient_name:
        for idx, line in enumerate(lines[:-1]):
            if "R$" in line:
                candidate = lines[idx + 1].strip()
                if (
                    candidate
                    and not _looks_like_section_label(candidate)
                    and not CPF_CNPJ_RE.search(candidate)
                    and "origem" not in normalize_text(candidate).replace(" ", "")
                    and ":" not in candidate
                    and len(candidate) >= 6
                ):
                    recipient_name = candidate
                    break

    recipient_doc = _extract_labeled_value(
        recipient_scope, ("cpf/cnpj", "cpf / cnpj", "cpf", "cnpj", "documento")
    )
    if not recipient_doc and recipient_lines:
        doc_match = CPF_CNPJ_RE.search("\n".join(recipient_lines))
        if doc_match:
            recipient_doc = doc_match.group(1)

    recipient_key = _find_key(recipient_scope)
    if not recipient_key and recipient_lines:
        recipient_key = _find_key(header_lines)

    recipient_institution = _find_institution(recipient_scope)
    recipient_account = _find_account(recipient_scope)

    payer_name = None
    if payer_lines:
        payer_name = _extract_labeled_value(
            payer_lines, ("nome do pagador", "pagador", "de", "nome")
        )
        if not payer_name and len(payer_lines) > 1:
            candidate = payer_lines[1]
            if not _looks_like_section_label(candidate) and ":" not in candidate:
                payer_name = candidate
    else:
        payer_name = _extract_labeled_value(lines, ("nome do pagador", "pagador", "quem pagou"))

    return PixReceiptData(
        is_pix=has_pix_signal and not is_disqualified,
        is_scheduled_or_incomplete=is_disqualified,
        amount=amount,
        recipient_name=recipient_name,
        recipient_document=recipient_doc,
        recipient_key=recipient_key,
        recipient_institution=recipient_institution,
        recipient_account=recipient_account,
        payer_name=payer_name,
        transaction_id=transaction_id,
        raw_text=cleaned_text,
        extraction_confidence=extraction_confidence,
    )


class LocalPixExtractor:
    """Unified 100% local extractor supporting text, PDF, and image Pix receipts."""

    def extract_text(self, text: str) -> PixReceiptData:
        return parse_pix_text(text, extraction_confidence=1.0)

    def extract_pdf(self, pdf_bytes: bytes) -> PixReceiptData:
        raw_text, conf = extract_text_from_pdf_bytes(pdf_bytes)
        return parse_pix_text(raw_text, extraction_confidence=conf)

    def extract_image(self, image_bytes: bytes) -> PixReceiptData:
        raw_text, conf = extract_text_from_image_bytes(image_bytes)
        return parse_pix_text(raw_text, extraction_confidence=conf)
