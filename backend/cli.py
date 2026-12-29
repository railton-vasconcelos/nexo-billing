"""Admin command line, run inside the API container.

    printf %s "$senha" | python -m backend.cli set-login <ap132|apj> <usuario>
    python -m backend.cli test-boleto    # baixa e lê o boleto do APJ; não grava nem envia nada

The password comes from stdin so it never shows up in the process list or shell history.
"""

from __future__ import annotations

import sys

from backend.api.deps import get_login_units
from backend.db.session import get_session_factory, init_db
from backend.integrations.enel_email import unlock_and_extract_enel_pdf
from backend.integrations.imob_site import fetch_latest_boleto
from backend.integrations.rent_boleto import parse_rent_boleto
from backend.services.credential_service import CredentialError, set_login
from config.units import UNIT_IDS, get_unit_settings

USAGE = f"uso: python -m backend.cli set-login <{'|'.join(UNIT_IDS)}> <usuario>  (senha pela entrada padrão)"


def main(argv: list[str]) -> int:
    if argv == ["test-boleto"]:
        pdf, _ = fetch_latest_boleto(get_unit_settings("apj"))
        boleto = parse_rent_boleto(unlock_and_extract_enel_pdf(pdf)[0])
        print(f"OK: boleto {boleto.number}, venc. {boleto.due_date:%d/%m/%Y}, R$ {boleto.total}")
        return 0
    if len(argv) != 3 or argv[0] != "set-login" or argv[1] not in UNIT_IDS:
        print(USAGE, file=sys.stderr)
        return 2
    _, unit, username = argv
    password = sys.stdin.read().rstrip("\r\n")
    init_db()
    with get_session_factory()() as db:
        try:
            login = set_login(db, get_login_units(), unit, username, password, actor="cli")
        except CredentialError as exc:
            print(exc, file=sys.stderr)
            return 1
    print(f"Login de {unit} agora é {login.username}. Sessões antigas foram encerradas.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
