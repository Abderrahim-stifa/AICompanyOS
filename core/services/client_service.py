"""Validated client use-cases with injectable repository and audit logger."""
from core.repositories.client_repository import ClientRepository
from core.validator import clean_id, validate_client


class ClientService:
    def __init__(self, repository, logger=None):
        self.repository = repository
        self.logger = logger

    def _log_external(self, action, client_id, user_name, old=None, new=None):
        # The native SQLite repository records audit rows atomically with CRUD.
        # Injected repositories use the logger contract for the same event.
        if self.logger is not None and not isinstance(self.repository, ClientRepository):
            self.logger.log(
                action=action, entity_type="CLIENT", entity_id=client_id,
                user_name=user_name, details=(new or old or {}).get("name", ""),
                old_values=old, new_values=new,
            )

    def create_client(self, data, user_name="system"):
        cleaned = validate_client(data)
        created = self.repository.create(cleaned, user_name=user_name)
        self._log_external("CREATE", created["id"], user_name, new=created)
        return created

    def update_client(self, client_id, data, user_name="system"):
        client_id = clean_id(client_id, "client id")
        old = self.repository.get_by_id(client_id) if self.logger else None
        updated = self.repository.update(client_id, validate_client(data), user_name=user_name)
        self._log_external("UPDATE", client_id, user_name, old=old, new=updated)
        return updated

    def delete_client(self, client_id, user_name="system"):
        client_id = clean_id(client_id, "client id")
        old = self.repository.get_by_id(client_id) if self.logger else None
        result = self.repository.delete(client_id, user_name=user_name)
        self._log_external("DELETE", client_id, user_name, old=old)
        return result

    def get_client(self, client_id):
        return self.repository.get_by_id(clean_id(client_id, "client id"))

    def list_clients(self):
        return self.repository.list()
