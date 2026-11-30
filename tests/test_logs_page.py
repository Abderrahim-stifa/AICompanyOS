"""Privacy tests for the activity log summary view."""
from pages.logs_page import prepare_activity_log_frame


def test_activity_log_view_redacts_details_and_omits_raw_snapshots():
    frame = prepare_activity_log_frame([{
        "id": 4,
        "action": "UPDATE_TASK",
        "entity_type": "TASK",
        "entity_id": 12,
        "user_name": "manager",
        "details": "Contact: owner@example.test, +212 612 345 678; IBAN MA640000000000000000000000",
        "old_values": '{"client_email":"owner@example.test"}',
        "new_values": '{"bank_iban":"MA640000000000000000000000"}',
        "created_at": "2026-11-30T05:00:00Z",
    }])

    assert "old_values" not in frame.columns
    assert "new_values" not in frame.columns
    details = frame.loc[0, "التفاصيل"]
    assert "owner@example.test" not in details
    assert "612 345 678" not in details
    assert "[REDACTED_EMAIL]" in details
    assert "[REDACTED_IBAN]" in details
    assert frame.loc[0, "العملية"] == "تعديل مهمة"
