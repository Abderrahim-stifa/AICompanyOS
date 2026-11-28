from unittest.mock import Mock

from core.repositories.client_repository import ClientRepository
from core.services.client_service import ClientService


def test_create_client_calls_repository_and_audit_logger():
    repository, logger = Mock(), Mock()
    repository.create.return_value = {"id": 7, "name": "Atlas"}
    service = ClientService(repository, logger)
    result = service.create_client(
        {"name": "Atlas", "email": "atlas@test.com", "phone": "0600000000"},
        user_name="user1",
    )
    assert result["id"] == 7
    repository.create.assert_called_once_with(
        {"name": "Atlas", "email": "atlas@test.com", "phone": "0600000000"},
        user_name="user1",
    )
    logger.log.assert_called_once()
    assert logger.log.call_args.kwargs["entity_type"] == "CLIENT"


def test_client_service_uses_real_database_and_audit(temp_db):
    service = ClientService(ClientRepository(temp_db))
    client = service.create_client({"name": "Atlas", "email": "atlas@test.com"})
    updated = service.update_client(client["id"], {"name": "Atlas Studio", "email": "studio@test.com"})
    assert updated["name"] == "Atlas Studio"
    assert service.get_client(client["id"])["email"] == "studio@test.com"
    with temp_db.connect() as conn:
        rows = conn.execute(
            "SELECT action FROM activity_logs WHERE entity_type='CLIENT' AND entity_id=? ORDER BY id",
            (client["id"],),
        ).fetchall()
    assert [row["action"] for row in rows] == ["CREATE", "UPDATE"]
