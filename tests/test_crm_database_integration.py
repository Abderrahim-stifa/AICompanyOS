"""Integration tests against the real application database layer."""


def test_client_and_project_crud_preserve_relationships(temp_db):
    client = temp_db.add_client(
        {"name": "Atlas", "email": "atlas@example.test", "phone": "0600000000"}
    )
    project = temp_db.add_project(
        {
            "name": "Website",
            "client_id": client["id"],
            "status": "new",
            "budget": 1200,
            "currency": "MAD",
        }
    )

    updated_client = temp_db.update_client(
        client["id"],
        {"name": "Atlas Studio", "email": "studio@example.test", "phone": "0611111111"},
    )
    updated_project = temp_db.update_project(
        project["id"],
        {
            "name": "Website v2",
            "client_id": client["id"],
            "status": "active",
            "budget": 1800,
            "currency": "MAD",
        },
    )

    assert updated_client["name"] == "Atlas Studio"
    assert updated_project["name"] == "Website v2"
    assert temp_db.list_projects(project["id"])[0]["client_name"] == "Atlas Studio"


def test_project_rejects_unknown_client(temp_db):
    import pytest

    with pytest.raises(LookupError, match="client #99999 not found"):
        temp_db.add_project(
            {
                "name": "Orphan project",
                "client_id": 99999,
                "status": "new",
                "budget": 0,
                "currency": "MAD",
            }
        )
