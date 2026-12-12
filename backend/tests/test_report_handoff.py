from backend.tests.test_reports import reporting, submit


def test_copilot_report_handoff_is_authorized_and_redacted(reporting):
    client, auth, _ = reporting
    created = submit(client, auth["owner"], {"description": "TEST confidential handoff text",
                     "category": "pothole", "location": {"latitude": 30.7333, "longitude": 76.7794, "confirmed": True}}).json()
    endpoint = "/api/copilot/query"
    query = {"message": "Show this report", "context": {"report_id": created["id"], "selected_cell_id": "890000000000000",
                                                     "remember": True}}
    for role in ("owner", "official"):
        result = client.post(endpoint, headers=auth[role], json=query).json()
        assert result["status"] == "answered" and result["map_actions"][0]["cell_ids"] == [created["h3_id"]]
        assert "unverified" in result["answer"] and "confidential" not in result["answer"]
        saved = client.get(f"/api/copilot/conversations/{result['conversation_id']}", headers=auth[role]).json()
        assert saved["turns"][0]["answer"] is None and not saved["turns"][0]["map_actions"]
    denied = client.post(endpoint, headers=auth["other"], json=query).json()
    assert denied["status"] == "insufficient_evidence" and denied["map_actions"] == []
