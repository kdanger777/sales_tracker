def test_index_renders(client):
    response = client.get("/")

    assert response.status_code == 200
    assert b"<html" in response.data.lower()


def test_index_renders_with_active_shift(client, make_shift):
    make_shift(hours=None)

    assert client.get("/").status_code == 200


def test_admin_page_shows_tables_and_rows(client, make_shift):
    make_shift(hours=1, lead_minutes=[5])

    page = client.get("/admin/db").get_data(as_text=True)

    assert "<h2>shift</h2>" in page
    assert "<h2>lead</h2>" in page
    assert "<th>notes</th>" in page
    assert "seeded lead" in page
