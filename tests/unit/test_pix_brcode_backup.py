import sqlite3
from datetime import date, timedelta
from decimal import Decimal

from backend.domain.pix_brcode import build_pix_copy_paste
from config.settings import Settings
from workers.jobs import job_daily_backup


def test_copy_paste_matches_bcb_manual_example():
    # CRC de referência: exemplo do Manual de Padrões para Iniciação do Pix (sem valor).
    example = (
        "00020126580014br.gov.bcb.pix0136123e4567-e12b-12d1-a456-426655440000"
        "5204000053039865802BR5913Fulano de Tal6008BRASILIA62070503***6304"
    )
    import binascii

    assert f"{binascii.crc_hqx(example.encode(), 0xFFFF):04X}" == "1D3D"

    code = build_pix_copy_paste(key="a@b.com", recipient="João (Nubank)", amount=Decimal("237.5"))
    assert "0014br.gov.bcb.pix0107a@b.com" in code
    assert "5406237.50" in code
    assert "5913JOAO (NUBANK)" in code
    assert code[-4:] == f"{binascii.crc_hqx(code[:-4].encode(), 0xFFFF):04X}"


def test_backup_is_readable_and_rotates(tmp_path):
    db = tmp_path / "ap132.db"
    with sqlite3.connect(db) as conn:
        conn.execute("create table t(x)")
        conn.execute("insert into t values (1)")
    cfg = Settings(database_url=f"sqlite:///{db}")

    for day in range(4):
        result = job_daily_backup(settings=cfg, today=date(2026, 12, 1) + timedelta(day), keep=2)
    assert result["status"] == "ok"
    files = sorted((tmp_path / "backups").iterdir())
    assert [f.name for f in files] == ["ap132-2026-12-03.db", "ap132-2026-12-04.db"]
    with sqlite3.connect(files[-1]) as conn:
        assert conn.execute("select x from t").fetchone() == (1,)
