def _issue(key="DP-1", summary="Fix login", cat="new", priority="High"):
    return {
        "key": key,
        "fields": {
            "summary": summary,
            "status": {"statusCategory": {"key": cat}},
            "priority": {"name": priority},
            "assignee": {"displayName": "Santi"},
        },
    }


def test_created_event_creates_task(client):
    r = client.post(
        "/integrations/jira/webhook",
        json={"webhookEvent": "jira:issue_created", "issue": _issue()},
    )
    assert r.status_code == 200
    assert r.json()["action"] == "created"
    task = client.get(f"/tasks/{r.json()['task_id']}").json()
    assert task["jira_key"] == "DP-1"
    assert task["priority"] == "high"
    assert task["status"] == "todo"


def test_updated_event_updates_status(client):
    client.post(
        "/integrations/jira/webhook", json={"webhookEvent": "jira:issue_created", "issue": _issue()}
    )
    r = client.post(
        "/integrations/jira/webhook",
        json={"webhookEvent": "jira:issue_updated", "issue": _issue(cat="done")},
    )
    assert r.json()["action"] == "updated"
    assert client.get(f"/tasks/{r.json()['task_id']}").json()["status"] == "done"


def test_deleted_event(client):
    client.post(
        "/integrations/jira/webhook", json={"webhookEvent": "jira:issue_created", "issue": _issue()}
    )
    r = client.post(
        "/integrations/jira/webhook",
        json={"webhookEvent": "jira:issue_deleted", "issue": _issue()},
    )
    assert r.json()["action"] == "deleted"


def test_missing_key_400(client):
    r = client.post(
        "/integrations/jira/webhook", json={"webhookEvent": "jira:issue_created", "issue": {}}
    )
    assert r.status_code == 400
