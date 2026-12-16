from scripts import export_public_demo as demo


def test_public_demo_contains_aggregates_and_policy_examples_only(monkeypatch):
    monkeypatch.setattr(demo, "get_kpis", lambda path, **period: {
        **dict.fromkeys(demo.OVERVIEW_FIELDS, 17), "private_extra": "do not publish"
    })
    monkeypatch.setattr(demo, "get_order_anomalies", lambda path, **period: {"series": []})
    from src.security.sql import QueryResult
    monkeypatch.setattr(demo, "execute_safe_query", lambda sql, path:
                        QueryResult(("status", "orders"), (("Completed", 17),), False))
    payload = demo.make_payload(None)
    assert set(payload["reports"]) == {"all", "2024", "2025"}
    assert set(payload["reports"]["all"]["kpis"]) == demo.OVERVIEW_FIELDS
    assert "private_extra" not in str(payload)
    assert payload["questions"]["returns"]["evidence"][0]["source"] == "returns.md"
    assert payload["questions"]["sql"]["rows"] == (("Completed", 17),)


def test_public_build_rejects_existing_output_without_modifying_it(tmp_path, monkeypatch):
    import sys
    existing = tmp_path / "existing"
    existing.mkdir()
    marker = existing / "sentinel"
    marker.write_text("preserve")
    monkeypatch.setattr(sys, "argv", ["export_public_demo", "--output", str(existing)])
    import pytest
    with pytest.raises(FileExistsError):
        demo.main()
    assert marker.read_text() == "preserve"
