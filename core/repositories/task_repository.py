"""Task persistence adapter over the application's SQLite Database.

Database owns the transaction boundary and writes audit events atomically with
CRUD mutations. This adapter deliberately does not open a second connection.
"""
from core.services.interfaces import ITaskRepository


class TaskRepository(ITaskRepository):
    def __init__(self, database):
        self.database = database

    def create(self, data, user_name="system"):
        return self.database.add_task(data, user_name=user_name)

    def update(self, task_id, data, user_name="system"):
        try:
            return self.database.update_task(task_id, user_name=user_name, **data)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def delete(self, task_id, user_name="system"):
        try:
            return self.database.delete_task(task_id, user_name=user_name)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def soft_delete(self, task_id, user_name="system"):
        try:
            return self.database.soft_delete_task(task_id, user_name=user_name)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def restore(self, task_id, user_name="system"):
        try:
            return self.database.restore_task(task_id, user_name=user_name)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def list_deleted(self):
        return self.database.list_deleted_tasks()

    def assign_role_agent(self, task_id, agent_key, user_name="system"):
        try:
            return self.database.assign_role_agent(task_id, agent_key, user_name=user_name)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def unassign_role_agent(self, task_id, user_name="system"):
        try:
            return self.database.unassign_role_agent(task_id, user_name=user_name)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def set_status(self, task_id, status):
        try:
            return self.database.set_task_status(task_id, status)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def save_result(self, task_id, result):
        try:
            return self.database.save_task_result(task_id, result)
        except LookupError as exc:
            raise ValueError(str(exc)) from exc

    def get_by_id(self, task_id):
        return self.database.get_task(task_id)

    def list(self, status=None):
        return self.database.list_tasks(status)
