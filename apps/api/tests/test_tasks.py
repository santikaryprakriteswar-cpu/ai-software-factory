def test_task_crud(client):
    r = client.post("/tasks", json={"title": "Wire up CI", "priority": "high"})
    assert r.status_code == 201
    tid = r.json()["id"]

    r = client.patch(f"/tasks/{tid}", json={"status": "in_progress", "assignee": "santi"})
    assert r.json()["status"] == "in_progress"
    assert r.json()["assignee"] == "santi"

    assert client.get(f"/tasks/{tid}").status_code == 200
    assert client.delete(f"/tasks/{tid}").status_code == 204
    assert client.get(f"/tasks/{tid}").status_code == 404


def test_invalid_status_rejected(client):
    r = client.post("/tasks", json={"title": "x", "status": "blocked"})
    assert r.status_code == 422
