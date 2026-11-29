"""Validated project use-cases with injectable repository and audit logger."""
from core.repositories.project_repository import ProjectRepository
from core.validator import PROJECT_STATUSES, clean_choice, clean_id, validate_project


class ProjectService:
    def __init__(self, repository, default_currency="USD", logger=None):
        self.repository = repository
        self.default_currency = default_currency
        self.logger = logger

    def _log_external(self, action, project_id, user_name, old=None, new=None):
        if self.logger is not None and not isinstance(self.repository, ProjectRepository):
            self.logger.log(
                action=action, entity_type="PROJECT", entity_id=project_id,
                user_name=user_name, details=(new or old or {}).get("name", ""),
                old_values=old, new_values=new,
            )

    def create_project(self, data, user_name="system"):
        cleaned = validate_project(data, self.default_currency)
        created = self.repository.create(cleaned, user_name=user_name)
        self._log_external("CREATE", created["id"], user_name, new=created)
        return created

    def update_project(self, project_id, data, user_name="system"):
        project_id = clean_id(project_id, "project id")
        old = self.repository.get_by_id(project_id) if self.logger else None
        updated = self.repository.update(
            project_id, validate_project(data, self.default_currency), user_name=user_name
        )
        self._log_external("UPDATE", project_id, user_name, old=old, new=updated)
        return updated

    def set_project_status(self, project_id, status, user_name="system"):
        project_id = clean_id(project_id, "project id")
        status = clean_choice(status, "status", PROJECT_STATUSES)
        old = self.repository.get_by_id(project_id) if self.logger else None
        self.repository.set_status(project_id, status, user_name=user_name)
        updated = self.repository.get_by_id(project_id)
        self._log_external("UPDATE", project_id, user_name, old=old,
                           new={"status": status, **updated})
        return None

    def delete_project(self, project_id, user_name="system"):
        project_id = clean_id(project_id, "project id")
        old = self.repository.get_by_id(project_id) if self.logger else None
        result = self.repository.delete(project_id, user_name=user_name)
        self._log_external("DELETE", project_id, user_name, old=old)
        return result

    def get_project(self, project_id):
        return self.repository.get_by_id(clean_id(project_id, "project id"))

    def list_projects(self):
        return self.repository.list()
