"""Project persistence adapter over the established Database transaction layer."""


class ProjectRepository:
    def __init__(self, database):
        self.database = database

    def create(self, data, user_name="system"):
        return self.database.add_project(data, user_name=user_name)

    def update(self, project_id, data, user_name="system"):
        return self.database.update_project(project_id, data, user_name=user_name)

    def set_status(self, project_id, status, user_name="system"):
        return self.database.set_project_status(project_id, status, user_name=user_name)

    def delete(self, project_id, user_name="system"):
        return self.database.delete_project(project_id, user_name=user_name)

    def get_by_id(self, project_id):
        rows = self.database.list_projects(project_id)
        if not rows:
            raise LookupError(f"project #{project_id} not found")
        return rows[0]

    def list(self):
        return self.database.list_projects()
