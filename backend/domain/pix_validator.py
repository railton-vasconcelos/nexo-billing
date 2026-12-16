"""Strict Pix receipt validation domain rules (zero false positives)."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Literal

from backend.domain.billing import quantize_money

ValidationStatus = Literal["approved", "divergente", "em_analise"]

STOPWORDS = {"de", "da", "do", "das", "dos", "e", "s", "a", "ltda", "me", "sa"}


def normalize_text(value: str | None) -> str:
    """Remove accents, lowercase, and collapse whitespace for resilient comparisons."""
    if not value:
        return ""
    nfkd = unicodedata.normalize("NFKD", value)
    without_accents = "".join(ch for ch in nfkd if not unicodedata.combining(ch))
    cleaned = re.sub(r"[^a-z0-9@._\-/+\s]", " ", without_accents.lower())
    return re.sub(r"\s+", " ", cleaned).strip()


def digits_only(value: str | None) -> str:
    if not value:
        return ""
    return re.sub(r"\D+", "", value)


def _significant_tokens(value: str) -> list[str]:
    return [
        tok
        for tok in normalize_text(value).split()
        if (len(tok) > 1 or tok.isdigit()) and tok not in STOPWORDS
    ]


def _names_match(extracted: str, expected_names: Sequence[str]) -> bool:
    norm_ext = normalize_text(extracted)
    if not norm_ext:
        return False
    ext_compact = norm_ext.replace(" ", "")
    ext_tokens = set(_significant_tokens(norm_ext))
    for expected in expected_names:
        norm_exp = normalize_text(expected)
        if not norm_exp:
            continue
        exp_compact = norm_exp.replace(" ", "")
        if len(exp_compact) >= 10 and (exp_compact == ext_compact or exp_compact in ext_compact):
            return True
        if (norm_exp == norm_ext or norm_exp in norm_ext or norm_ext in norm_exp) and (
            len(ext_tokens) >= 2 or len(norm_ext) >= 6
        ):
            return True
        exp_tokens = _significant_tokens(norm_exp)
        if len(exp_tokens) >= 2 and all(tok in ext_tokens for tok in exp_tokens):
            return True
    return False


def _document_matches(extracted_doc: str | None, expected_doc: str | None) -> bool:
    """Support exact CPF/CNPJ match or masked Brazilian CPF (e.g. ***.456.789-**)."""
    if not extracted_doc or not expected_doc:
        return False
    exp_digits = digits_only(expected_doc)
    ext_digits = digits_only(extracted_doc)
    if not exp_digits or not ext_digits:
        return False
    if ext_digits == exp_digits:
        return True
    # Brazilian banks commonly mask CPF showing middle 6 digits (positions 3..9)
    if len(exp_digits) == 11 and len(ext_digits) == 6 and ext_digits == exp_digits[3:9]:
        return True
    return False


def _key_matches(extracted_key: str, expected_keys: Sequence[str]) -> bool:
    norm_ext = normalize_text(extracted_key).replace(" ", "")
    ext_digits = digits_only(extracted_key)
    for expected in expected_keys:
        norm_exp = normalize_text(expected).replace(" ", "")
        if not norm_exp:
            continue
        if norm_ext == norm_exp:
            return True
        exp_digits = digits_only(expected)
        if exp_digits and ext_digits and len(exp_digits) >= 8:
            # Handle +55 vs local phone key
            if exp_digits == ext_digits or exp_digits.endswith(ext_digits) or ext_digits.endswith(exp_digits):
                return True
    return False


def _institution_matches(extracted_inst: str, expected_institutions: Sequence[str]) -> bool:
    # O OCR costuma engolir os espaços ("MercadoPagoIpLTDA"), então compara sem eles.
    norm_ext = normalize_text(extracted_inst).replace(" ", "")
    if not norm_ext:
        return False
    for expected in expected_institutions:
        norm_exp = normalize_text(expected).replace(" ", "")
        if not norm_exp:
            continue
        if norm_exp in norm_ext or norm_ext in norm_exp:
            return True
    return False


def _account_matches(extracted_account: str, expected_hints: Sequence[str]) -> bool:
    norm_ext = normalize_text(extracted_account)
    ext_digits = digits_only(extracted_account)
    for hint in expected_hints:
        norm_hint = normalize_text(hint)
        hint_digits = digits_only(hint)
        if norm_hint and norm_hint in norm_ext:
            return True
        if hint_digits and len(hint_digits) >= 4 and hint_digits in ext_digits:
            return True
    return False


@dataclass(frozen=True)
class PixReceiptData:
    is_pix: bool
    is_scheduled_or_incomplete: bool = False
    amount: Decimal | None = None
    recipient_name: str | None = None
    recipient_document: str | None = None
    recipient_key: str | None = None
    recipient_institution: str | None = None
    recipient_account: str | None = None
    payer_name: str | None = None
    transaction_id: str | None = None
    raw_text: str = ""
    extraction_confidence: float = 1.0


@dataclass(frozen=True)
class ExpectedPixDestination:
    recipient_names: list[str] = field(default_factory=list)
    recipient_document: str | None = None
    keys: list[str] = field(default_factory=list)
    institutions: list[str] = field(default_factory=list)
    account_hints: list[str] = field(default_factory=list)
    # Contas do mesmo recebedor que dão baixa, mas não são a conta de cobrança.
    tolerated_institutions: list[str] = field(default_factory=list)
    amount_tolerance: Decimal = Decimal("0.00")
    underpay_tolerance: Decimal = Decimal("2.00")
    allow_overpay: bool = True

    def is_configured(self) -> bool:
        has_recipient = bool(self.recipient_names or self.recipient_document)
        has_destination = bool(self.keys or self.institutions or self.account_hints)
        return has_recipient and has_destination


@dataclass(frozen=True)
class PixValidationResult:
    status: ValidationStatus
    is_valid_pix: bool
    recipient_matched: bool
    destination_matched: bool
    amount_matched: bool
    reasons: list[str] = field(default_factory=list)
    wrong_account: bool = False


def validate_pix_receipt(
    *,
    receipt: PixReceiptData,
    expected_dest: ExpectedPixDestination,
    expected_amount: Decimal,
) -> PixValidationResult:
    """Strictly validate a Pix receipt against expected recipient, destination account, and amount.

    NEVER returns 'approved' unless:
      1. Receipt is a completed Pix transfer (not scheduled/failed/non-Pix).
      2. Expected destination configuration is present.
      3. Recipient matches configured recipient name or document.
      4. Destination key/institution/account matches and has zero explicit contradictions.
      5. Amount matches expected_amount within configured tolerance (default 0.00).
    """
    reasons: list[str] = []
    has_divergence = False
    needs_manual_analysis = False

    if not expected_dest.is_configured():
        return PixValidationResult(
            status="em_analise",
            is_valid_pix=receipt.is_pix,
            recipient_matched=False,
            destination_matched=False,
            amount_matched=False,
            reasons=[
                "Conta de destino Pix não está completamente configurada no .env (recebedor + chave/instituição/conta)."
            ],
        )

    if receipt.is_scheduled_or_incomplete:
        return PixValidationResult(
            status="divergente",
            is_valid_pix=False,
            recipient_matched=False,
            destination_matched=False,
            amount_matched=False,
            reasons=["Comprovante indica Pix agendado, pendente, cancelado ou não concluído."],
        )

    if not receipt.is_pix:
        raw_len = len(normalize_text(receipt.raw_text))
        if raw_len < 15:
            return PixValidationResult(
                status="em_analise",
                is_valid_pix=False,
                recipient_matched=False,
                destination_matched=False,
                amount_matched=False,
                reasons=["Comprovante ilegível ou com texto insuficiente para validação automática."],
            )
        return PixValidationResult(
            status="divergente",
            is_valid_pix=False,
            recipient_matched=False,
            destination_matched=False,
            amount_matched=False,
            reasons=["Documento/mensagem não possui indicadores válidos de comprovante Pix concluído."],
        )

    # 1. Validação do valor
    target_amount = quantize_money(expected_amount)
    underpay_tol = max(
        quantize_money(expected_dest.amount_tolerance),
        quantize_money(expected_dest.underpay_tolerance),
    )
    overpay_tol = quantize_money(expected_dest.amount_tolerance)
    amount_matched = False
    if receipt.amount is None:
        needs_manual_analysis = True
        reasons.append("Valor do Pix não identificado no comprovante.")
    else:
        extracted_amount = quantize_money(receipt.amount)
        if extracted_amount >= target_amount:
            if expected_dest.allow_overpay or (extracted_amount - target_amount) <= overpay_tol:
                amount_matched = True
            else:
                has_divergence = True
                reasons.append(
                    f"Valor divergente: comprovante R$ {extracted_amount:.2f}, esperado R$ {target_amount:.2f}."
                )
        else:
            shortfall = target_amount - extracted_amount
            if shortfall <= underpay_tol:
                amount_matched = True
            else:
                has_divergence = True
                reasons.append(
                    f"Valor divergente: comprovante R$ {extracted_amount:.2f}, esperado R$ {target_amount:.2f}."
                )

    # 2. Validação do recebedor (para quem foi enviado)
    recipient_matched = False
    name_checked = bool(receipt.recipient_name and receipt.recipient_name.strip())
    doc_checked = bool(receipt.recipient_document and receipt.recipient_document.strip())

    name_ok = (
        _names_match(receipt.recipient_name, expected_dest.recipient_names)
        if name_checked and expected_dest.recipient_names
        else False
    )
    doc_ok = (
        _document_matches(receipt.recipient_document, expected_dest.recipient_document)
        if doc_checked and expected_dest.recipient_document
        else False
    )

    if name_ok or doc_ok:
        # Check for explicit contradiction: e.g., name matched nothing while document matched, or vice versa
        if name_checked and expected_dest.recipient_names and not name_ok:
            has_divergence = True
            reasons.append(
                f"Nome do recebedor divergente: encontrado '{receipt.recipient_name}'."
            )
        elif doc_checked and expected_dest.recipient_document and not doc_ok:
            has_divergence = True
            reasons.append(
                f"Documento do recebedor divergente: encontrado '{receipt.recipient_document}'."
            )
        else:
            recipient_matched = True
    elif name_checked or doc_checked:
        has_divergence = True
        found_label = receipt.recipient_name or receipt.recipient_document
        reasons.append(f"Recebedor divergente do configurado: encontrado '{found_label}'.")
    else:
        needs_manual_analysis = True
        reasons.append("Recebedor não identificado no comprovante.")

    # 3. Validação da conta / chave / instituição de destino
    destination_positive_hits = 0
    destination_fields_present = 0

    # Na conta tolerada, chave e agência são outras: não contam como divergência.
    wrong_account = bool(receipt.recipient_institution) and _institution_matches(
        receipt.recipient_institution, expected_dest.tolerated_institutions
    )
    if wrong_account:
        destination_fields_present = destination_positive_hits = 1

    if not wrong_account and receipt.recipient_key and receipt.recipient_key.strip():
        destination_fields_present += 1
        if expected_dest.keys:
            if _key_matches(receipt.recipient_key, expected_dest.keys):
                destination_positive_hits += 1
            else:
                has_divergence = True
                reasons.append(f"Chave Pix de destino divergente: encontrada '{receipt.recipient_key}'.")

    if not wrong_account and receipt.recipient_institution and receipt.recipient_institution.strip():
        destination_fields_present += 1
        if expected_dest.institutions:
            if _institution_matches(receipt.recipient_institution, expected_dest.institutions):
                destination_positive_hits += 1
            else:
                has_divergence = True
                reasons.append(
                    f"Instituição/banco de destino divergente: encontrado '{receipt.recipient_institution}'."
                )

    if not wrong_account and receipt.recipient_account and receipt.recipient_account.strip():
        destination_fields_present += 1
        if expected_dest.account_hints:
            if _account_matches(receipt.recipient_account, expected_dest.account_hints):
                destination_positive_hits += 1
            else:
                has_divergence = True
                reasons.append(
                    f"Conta/agência de destino divergente: encontrada '{receipt.recipient_account}'."
                )

    destination_matched = destination_positive_hits > 0 and not any(
        "destino divergente" in r for r in reasons
    )

    if destination_fields_present == 0:
        needs_manual_analysis = True
        reasons.append("Conta, chave ou instituição de destino não identificada no comprovante.")
    elif destination_positive_hits == 0 and not has_divergence:
        needs_manual_analysis = True
        reasons.append(
            "Dados de destino lidos no comprovante não puderam ser confirmados contra os campos configurados."
        )

    if has_divergence:
        return PixValidationResult(
            status="divergente",
            is_valid_pix=True,
            recipient_matched=recipient_matched,
            destination_matched=destination_matched,
            amount_matched=amount_matched,
            reasons=reasons,
        )

    if needs_manual_analysis or not (recipient_matched and destination_matched and amount_matched):
        return PixValidationResult(
            status="em_analise",
            is_valid_pix=True,
            recipient_matched=recipient_matched,
            destination_matched=destination_matched,
            amount_matched=amount_matched,
            reasons=reasons or ["Informações insuficientes para baixa automática."],
        )

    return PixValidationResult(
        status="approved",
        is_valid_pix=True,
        recipient_matched=True,
        destination_matched=True,
        amount_matched=True,
        reasons=[],
        wrong_account=wrong_account,
    )


def match_resident_by_payer_name(
    payer_name: str | None,
    candidates: Sequence[tuple[int, str, str | None]],
) -> int | None:
    """Suggest a resident_id from payer_name against (id, name, comma-separated aliases).

    Used ONLY as a suggestion for manual review when the WhatsApp number is unknown.
    """
    if not payer_name or not payer_name.strip():
        return None
    norm_payer = normalize_text(payer_name)
    # Pass 1: exact normalized match takes priority
    for resident_id, name, aliases in candidates:
        names = [name]
        if aliases:
            names.extend([a.strip() for a in aliases.split(",") if a.strip()])
        if any(normalize_text(n) == norm_payer for n in names if n):
            return resident_id
    # Pass 2: token-based match
    for resident_id, name, aliases in candidates:
        names = [name]
        if aliases:
            names.extend([a.strip() for a in aliases.split(",") if a.strip()])
        if _names_match(payer_name, names):
            return resident_id
    return None
