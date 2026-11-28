-- Additive indexes only: no table or user data is rewritten or removed.
CREATE INDEX IF NOT EXISTS idx_activity_logs_entity_created
    ON activity_logs(entity_type, entity_id, created_at DESC);

CREATE INDEX IF NOT EXISTS idx_projects_client_status
    ON projects(client_id, status);

CREATE INDEX IF NOT EXISTS idx_tasks_active_client_project
    ON tasks(client_id, project_id, updated_at DESC)
    WHERE deleted_at IS NULL;
