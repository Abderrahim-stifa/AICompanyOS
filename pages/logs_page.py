"""System activity history page."""
import pandas as pd
import streamlit as st

from core.audit_redaction import redact_audit_value


ACTION_AR = {
    "CREATE_TASK": "إنشاء مهمة",
    "UPDATE_TASK": "تعديل مهمة",
    "DELETE_TASK": "حذف مهمة",
}


def prepare_activity_log_frame(logs: list[dict]) -> pd.DataFrame:
    """Keep the activity view to safe summary fields and redact free-text details."""
    frame = pd.DataFrame(logs)
    if frame.empty:
        return frame
    columns = [
        column for column in
        ("id", "action", "entity_type", "entity_id", "user_name", "details", "created_at")
        if column in frame.columns
    ]
    frame = frame[columns].copy()
    if "action" in frame:
        frame["action"] = frame["action"].map(lambda value: ACTION_AR.get(value, value))
    if "details" in frame:
        frame["details"] = frame["details"].map(redact_audit_value)
    return frame.rename(columns={
        "id": "الرقم", "action": "العملية",
        "entity_type": "نوع الكيان", "entity_id": "رقم الكيان",
        "user_name": "المستخدم", "details": "التفاصيل",
        "created_at": "التاريخ",
    })


def show_logs_page(company) -> None:
    st.header("📜 سجل الأنشطة")
    logs = company.db.list_system_logs()
    if not logs:
        st.info("لا توجد أنشطة مسجلة بعد.")
        return
    st.dataframe(prepare_activity_log_frame(logs), width="stretch", hide_index=True)
