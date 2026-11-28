"""Client persistence adapter over the established Database transaction layer."""


class ClientRepository:
    def __init__(self, database):
        self.database = database

    def create(self, data, user_name="system"):
        return self.database.add_client(data, user_name=user_name)

    def update(self, client_id, data, user_name="system"):
        return self.database.update_client(client_id, data, user_name=user_name)

    def delete(self, client_id, user_name="system"):
        return self.database.delete_client(client_id, user_name=user_name)

    def get_by_id(self, client_id):
        for client in self.database.list_clients():
            if client["id"] == client_id:
                return client
        raise LookupError(f"client #{client_id} not found")

    def list(self):
        return self.database.list_clients()
