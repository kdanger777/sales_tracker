def test_index_renders(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"<html" in response.data.lower()


def test_index_renders_with_active_shift(client, make_shift):
    make_shift(hours=None)

    assert client.get("/").status_code == 200


def test_database_page_is_gone(client):
    assert client.get("/admin/db").status_code == 404
