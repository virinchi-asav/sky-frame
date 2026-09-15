"""Validates the reporting-module email delivery (HTML rendering, CSV
attachment, and the SMTP send call itself) without a real network call or
mailbox -- the SMTP client is dependency-injected the same way
pace_prediction.py injects its Groq client."""

import pytest

from app.services.mailer import render_materials_csv, render_report_html, send_report_email


def _sample_report():
    return {
        "project_id": 1,
        "project_name": "PLAN-Model.pdf",
        "generated_at": "2026-09-08T10:00:00",
        "dimension_analysis": {
            "building_length_ft": 130.25,
            "building_width_ft": 51.5,
            "wall_thickness_in": 9.0,
            "ffl_level_ft": 4.0,
            "wall_top_level_ft": 13.0,
            "eaves_level_ft": 20.0,
        },
        "wall_schedule": [
            {"side": "East Long Wall", "net_area_sqft": 938.25, "bricks_required": 4271},
            {"side": "West Long Wall", "net_area_sqft": 938.25, "bricks_required": 4271},
        ],
        "total_material_required": {
            "bricks": 12760,
            "cement_bags": 174.0,
            "sand_volume_cuft": 1087.6,
            "brick_working_days": 4.3,
            "cladding_area_sqft": 2835.3,
            "cladding_working_days": 2.9,
            "working_days": 7.2,
        },
        "assumptions": ["Door size assumed at 3.5x7.0 ft."],
        "pace_history": [
            {
                "computed_at": "2026-09-08T09:00:00",
                "completion_date": "2026-10-13T00:00:00",
                "material_needed": {"brick_count": 20932},
                "narrative": "The shed will take roughly 48.3 days.",
            }
        ],
        "progress_history": [
            {
                "id": 1,
                "timestamp": "2026-09-08T09:30:00",
                "completed_fraction": 0.45,
                "expected_fraction": 0.41,
                "variance_status": "on_track",
                "has_photo": False,
                "on_track": None,
                "detection_source": "manual",
                "detection_reasoning": None,
            }
        ],
    }


class FakeSMTPClient:
    def __init__(self):
        self.sent = []

    def send_message(self, msg):
        self.sent.append(msg)


def test_render_report_html_includes_key_figures():
    html = render_report_html(_sample_report())
    assert "PLAN-Model.pdf" in html
    assert "130.3" in html or "130.25" in html or "130.2" in html
    assert "East Long Wall" in html
    assert "12,760" in html
    assert "48.3 days" in html


def test_render_report_html_handles_no_pace_or_progress_history():
    report = _sample_report()
    report["pace_history"] = []
    report["progress_history"] = []
    html = render_report_html(report)
    assert "No pace prediction has been run yet" in html
    assert "No site progress has been logged yet" in html


def test_render_materials_csv_matches_totals():
    csv_text = render_materials_csv(_sample_report())
    assert "East Long Wall,938.2,4271" in csv_text or "East Long Wall,938.3,4271" in csv_text
    assert "Bricks (Nos),12760" in csv_text
    assert "Total (working days),7.2" in csv_text


def test_send_report_email_raises_without_recipients(monkeypatch):
    monkeypatch.delenv("REPORT_RECIPIENTS", raising=False)
    with pytest.raises(RuntimeError, match="recipients"):
        send_report_email(_sample_report(), smtp_client=FakeSMTPClient())


def test_send_report_email_raises_without_smtp_config(monkeypatch):
    monkeypatch.delenv("SMTP_HOST", raising=False)
    monkeypatch.delenv("SMTP_USERNAME", raising=False)
    monkeypatch.delenv("SMTP_PASSWORD", raising=False)
    with pytest.raises(RuntimeError, match="SMTP_HOST"):
        send_report_email(_sample_report(), recipients=["someone@example.com"], smtp_client=FakeSMTPClient())


def test_send_report_email_uses_env_recipients_and_sends(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("REPORT_RECIPIENTS", "a@example.com, b@example.com")

    client = FakeSMTPClient()
    used = send_report_email(_sample_report(), smtp_client=client)

    assert used == ["a@example.com", "b@example.com"]
    assert len(client.sent) == 1
    msg = client.sent[0]
    assert msg["To"] == "a@example.com, b@example.com"
    assert msg["From"] == "sender@example.com"
    assert "PLAN-Model.pdf" in msg["Subject"]


def test_send_report_email_explicit_recipients_override_env(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")
    monkeypatch.setenv("REPORT_RECIPIENTS", "ignored@example.com")

    client = FakeSMTPClient()
    used = send_report_email(_sample_report(), recipients=["explicit@example.com"], smtp_client=client)

    assert used == ["explicit@example.com"]
    assert client.sent[0]["To"] == "explicit@example.com"


def test_email_includes_a_csv_attachment(monkeypatch):
    monkeypatch.setenv("SMTP_HOST", "smtp.example.com")
    monkeypatch.setenv("SMTP_USERNAME", "sender@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "secret")

    client = FakeSMTPClient()
    send_report_email(_sample_report(), recipients=["a@example.com"], smtp_client=client)

    parts = list(client.sent[0].walk())
    attachments = [p for p in parts if p.get_content_disposition() == "attachment"]
    assert len(attachments) == 1
    assert attachments[0].get_filename() == "PLAN-Model-materials.csv"
