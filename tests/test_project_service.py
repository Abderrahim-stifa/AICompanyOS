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
