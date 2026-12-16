from sqlalchemy import create_engine, inspect, text

from backend.db.models import Resident
from backend.db.session import init_db


def test_display_name_prefers_nickname():
    assert Resident(name="Lucas Quinto", nickname="Luquinha").display_name == "Luquinha"
    assert Resident(name="Lucas Quinto", nickname=None).display_name == "Lucas Quinto"


def test_init_db_adds_nickname_to_old_table(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path}/old.db")
    with engine.begin() as conn:
        conn.execute(text("CREATE TABLE residents (id INTEGER PRIMARY KEY, name TEXT)"))
        conn.execute(text("INSERT INTO residents (name) VALUES ('Ana')"))
    init_db(engine)
    init_db(engine)  # reiniciar não pode quebrar
    assert "nickname" in {c["name"] for c in inspect(engine).get_columns("residents")}
    with engine.connect() as conn:
        assert conn.execute(text("SELECT name FROM residents")).scalar() == "Ana"
