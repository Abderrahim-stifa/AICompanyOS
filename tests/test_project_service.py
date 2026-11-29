from unittest.mock import Mock

import pytest

from core.repositories.client_repository import ClientRepository
from core.repositories.project_repository import ProjectRepository
from core.services.client_service import ClientService
from core.services.project_service import ProjectService


def test_create_project_calls_repository_and_logger():
    repository, logger = Mock(), Mock()
    repository.create.return_value = {"id": 4, "name": "Website"}
    service = ProjectService(repository, default_currency="MAD", logger=logger)
    result = service.create_project({"name": "Website", "client_id": 2, "budget": 1200}, user_name="user1")
    assert result["id"] == 4
    repository.create.assert_called_once()
    logger.log.assert_called_once()
    assert logger.log.call_args.kwargs["entity_type"] == "PROJECT"


def test_project_service_preserves_client_relationship(temp_db):
    client = ClientService(ClientRepository(temp_db)).create_client({"name": "Atlas"})
    service = ProjectService(ProjectRepository(temp_db), default_currency="MAD")
    project = service.create_project({"name": "Website", "client_id": client["id"], "budget": 1200})
    assert service.get_project(project["id"])["client_name"] == "Atlas"


def test_project_service_rejects_invalid_client(temp_db):
    service = ProjectService(ProjectRepository(temp_db))
    with pytest.raises(LookupError, match="client #99999 not found"):
        service.create_project({"name": "Orphan", "client_id": 99999})



def test_project_service_updates_status_and_audits(temp_db):
    service = ProjectService(ProjectRepository(temp_db))
    project = service.create_project({"name": "Website", "status": "new"})
    assert service.set_project_status(project["id"], "in_progress", user_name="reviewer") is None
    assert service.get_project(project["id"])["status"] == "in_progress"
    with temp_db.connect() as conn:
        audit = conn.execute(
            "SELECT action, user_name, old_values, new_values FROM activity_logs "
            "WHERE entity_type='PROJECT' AND entity_id=? ORDER BY id DESC LIMIT 1",
            (project["id"],),
        ).fetchone()
    assert audit["action"] == "UPDATE"
    assert audit["user_name"] == "reviewer"
    assert '"status": "new"' in audit["old_values"]
    assert '"status": "in_progress"' in audit["new_values"]


def test_project_service_rejects_invalid_status(temp_db):
    service = ProjectService(ProjectRepository(temp_db))
    project = service.create_project({"name": "Website"})
    with pytest.raises(ValueError, match="status must be one of"):
        service.set_project_status(project["id"], "archived")


def test_project_service_delete_preserves_task_and_audits_unlink(temp_db):
    service = ProjectService(ProjectRepository(temp_db))
    project = service.create_project({"name": "Website"})
    task = temp_db.add_task({
        "title": "Linked task",
        "description": "Task linked to project for deletion safety test",
        "source": "pytest",
        "category": "test",
        "price": 0,
        "currency": "MAD",
        "priority": "normal",
        "project_id": project["id"],
    })
    service.delete_project(project["id"], user_name="reviewer")
    assert temp_db.get_task(task["id"])["project_id"] is None
    assert service.list_projects() == []
    with temp_db.connect() as conn:
        rows = conn.execute(
            "SELECT action, entity_type, entity_id, user_name FROM activity_logs "
            "WHERE user_name='reviewer' ORDER BY id"
        ).fetchall()
    assert [(row["action"], row["entity_type"]) for row in rows] == [
        ("UNLINK_PROJECT", "TASK"), ("DELETE", "PROJECT")
    ]
