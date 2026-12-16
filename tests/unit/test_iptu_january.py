from backend.services.cycle_service import get_or_create_cycle


def test_january_has_no_iptu(db_session, test_settings):
    assert get_or_create_cycle(db_session, test_settings, "2027-01").iptu_amount == 0
    assert get_or_create_cycle(db_session, test_settings, "2027-02").iptu_amount > 0
