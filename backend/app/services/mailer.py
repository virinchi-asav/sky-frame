"""
Reporting module -- email delivery. Sends the same consolidated project
report /report already assembles (dimension/material takeoff + latest pace
prediction + site progress log) as an HTML email with a CSV materials
attachment, via SMTP (Office365, STARTTLS on 587 -- see BUILD.md-style env
vars in backend/.env: SMTP_HOST/PORT/USERNAME/PASSWORD, REPORT_RECIPIENTS).

Confirmed live against this mailbox: SMTP_PASSWORD is the account's regular
sign-in password (not a separate app/secret key -- an earlier attempt with a
different secret string got a clean 535 from Office365, while this password
authenticates and sends successfully). If a 535 ever recurs after a
credential rotation, check the mailbox's "Authenticated SMTP" setting in the
Microsoft 365 admin center before assuming the password itself is wrong --
that setting being off produces the identical generic 535 error.
"""

from __future__ import annotations

import csv
import io
import os
import smtplib
import socket
from email.mime.application import MIMEApplication
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText


def _env_recipients() -> list[str]:
    raw = os.getenv("REPORT_RECIPIENTS", "")
    return [addr.strip() for addr in raw.split(",") if addr.strip()]


def _fmt(n, digits: int = 1) -> str:
    if n is None:
        return "—"
    return f"{n:,.{digits}f}"


def render_report_html(report: dict) -> str:
    """An HTML email body mirroring ProjectReportPanel.jsx's sections, with
    inline styles -- most email clients strip <style> blocks and external
    CSS, so this can't reuse the frontend's Tailwind classes at all."""
    dim = report["dimension_analysis"]
    mat = report["total_material_required"]
    total_net_area = sum(s["net_area_sqft"] for s in report["wall_schedule"])
    latest_pace = report["pace_history"][0] if report.get("pace_history") else None

    def row(label: str, value: str) -> str:
        return (
            f'<tr><td style="padding:4px 12px;color:#64748b;">{label}</td>'
            f'<td style="padding:4px 12px;text-align:right;font-weight:600;">{value}</td></tr>'
        )

    wall_rows = "".join(
        f'<tr><td style="padding:4px 12px;">{s["side"]}</td>'
        f'<td style="padding:4px 12px;text-align:right;">{_fmt(s["net_area_sqft"])}</td>'
        f'<td style="padding:4px 12px;text-align:right;">{s["bricks_required"]:,}</td></tr>'
        for s in report["wall_schedule"]
    )

    progress_rows = "".join(
        f'<tr><td style="padding:4px 12px;">{p["timestamp"][:16].replace("T", " ")}</td>'
        f'<td style="padding:4px 12px;text-align:right;">{round(p["completed_fraction"] * 100)}%</td>'
        f'<td style="padding:4px 12px;text-align:right;color:#64748b;">{round(p["expected_fraction"] * 100)}%</td>'
        f'<td style="padding:4px 12px;text-align:right;">{p["variance_status"].replace("_", " ").title()}</td></tr>'
        for p in report.get("progress_history", [])
    )

    pace_block = (
        f'<p style="margin:4px 0 12px;font-size:13px;color:#334155;line-height:1.5;">{latest_pace["narrative"]}</p>'
        f'<p style="margin:0 0 16px;font-size:13px;"><b>Estimated completion:</b> {(latest_pace["completion_date"] or "—")[:10]}</p>'
        if latest_pace
        else '<p style="font-size:13px;color:#64748b;">No pace prediction has been run yet for this project.</p>'
    )

    assumptions_block = ""
    if report.get("assumptions"):
        items = "".join(f"<li>{a}</li>" for a in report["assumptions"])
        assumptions_block = (
            '<div style="background:#fffbeb;border:1px solid #fbbf24;border-radius:6px;padding:10px 14px;'
            'margin-bottom:18px;font-size:12px;color:#92400e;">'
            '<b>Assumed, not extracted</b><ul style="margin:6px 0 0;padding-left:18px;">' + items + "</ul></div>"
        )

    return f"""
    <div style="font-family:Arial,Helvetica,sans-serif;color:#1e293b;max-width:640px;">
      <div style="border-bottom:2px solid #1e293b;padding-bottom:8px;margin-bottom:16px;">
        <div style="font-size:11px;text-transform:uppercase;letter-spacing:0.05em;color:#64748b;">Project Report</div>
        <div style="font-size:20px;font-weight:700;">{report["project_name"]}</div>
        <div style="font-size:12px;color:#64748b;">Generated {report["generated_at"][:16].replace("T", " ")}</div>
      </div>

      {assumptions_block}

      <h3 style="font-size:13px;text-transform:uppercase;letter-spacing:0.04em;color:#334155;">1. Dimension Analysis</h3>
      <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:18px;">
        {row("Building", f'{_fmt(dim["building_length_ft"])} x {_fmt(dim["building_width_ft"])} ft')}
        {row("Wall thickness", f'{dim["wall_thickness_in"]}"')}
        {row("Wall top level", f'+{_fmt(dim["wall_top_level_ft"])} ft')}
        {row("Eaves level", f'+{_fmt(dim["eaves_level_ft"])} ft')}
      </table>

      <h3 style="font-size:13px;text-transform:uppercase;letter-spacing:0.04em;color:#334155;">2. Wall Schedule</h3>
      <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:18px;">
        <tr style="color:#64748b;text-align:left;border-bottom:1px solid #cbd5e1;">
          <th style="padding:4px 12px;font-weight:500;">Side</th>
          <th style="padding:4px 12px;font-weight:500;text-align:right;">Net sqft</th>
          <th style="padding:4px 12px;font-weight:500;text-align:right;">Bricks</th>
        </tr>
        {wall_rows}
        <tr style="font-weight:700;border-top:1px solid #cbd5e1;">
          <td style="padding:4px 12px;">Total</td>
          <td style="padding:4px 12px;text-align:right;">{_fmt(total_net_area)}</td>
          <td style="padding:4px 12px;text-align:right;">{mat["bricks"]:,}</td>
        </tr>
      </table>

      <h3 style="font-size:13px;text-transform:uppercase;letter-spacing:0.04em;color:#334155;">3. Total Material Required</h3>
      <table style="width:100%;border-collapse:collapse;font-size:13px;margin-bottom:18px;">
        {row("Bricks", f'{mat["bricks"]:,} Nos')}
        {row("Cement", f'{_fmt(mat["cement_bags"])} bags')}
        {row("Sand", f'{_fmt(mat["sand_volume_cuft"])} cu.ft')}
        {row("Cladding area", f'{_fmt(mat["cladding_area_sqft"], 0)} sqft')}
        {row("Total working days", f'{_fmt(mat["working_days"])} days')}
      </table>

      <h3 style="font-size:13px;text-transform:uppercase;letter-spacing:0.04em;color:#334155;">4. AI Pace Prediction</h3>
      {pace_block}

      <h3 style="font-size:13px;text-transform:uppercase;letter-spacing:0.04em;color:#334155;">5. Site Progress Log</h3>
      {(
        '<table style="width:100%;border-collapse:collapse;font-size:13px;">'
        '<tr style="color:#64748b;text-align:left;border-bottom:1px solid #cbd5e1;">'
        '<th style="padding:4px 12px;font-weight:500;">Logged</th>'
        '<th style="padding:4px 12px;font-weight:500;text-align:right;">Completed</th>'
        '<th style="padding:4px 12px;font-weight:500;text-align:right;">Expected</th>'
        '<th style="padding:4px 12px;font-weight:500;text-align:right;">Status</th></tr>'
        + progress_rows + "</table>"
        if report.get("progress_history")
        else '<p style="font-size:13px;color:#64748b;">No site progress has been logged yet.</p>'
      )}

      <p style="margin-top:24px;font-size:11px;color:#94a3b8;">
        Sent automatically by the BIM Pace Predictor reporting module. The full materials CSV is attached.
      </p>
    </div>
    """


def render_materials_csv(report: dict) -> str:
    """Same content/shape as the frontend's CSV export (ProjectReportPanel.jsx's
    reportToCsv) -- kept in sync deliberately so the emailed attachment matches
    what a user gets from the in-app "Export Materials" button."""
    mat = report["total_material_required"]
    total_net_area = sum(s["net_area_sqft"] for s in report["wall_schedule"])

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Project", report["project_name"]])
    writer.writerow(["Generated", report["generated_at"]])
    writer.writerow([])
    writer.writerow(["Wall Schedule"])
    writer.writerow(["Side", "Net sqft", "Bricks"])
    for s in report["wall_schedule"]:
        writer.writerow([s["side"], round(s["net_area_sqft"], 1), s["bricks_required"]])
    writer.writerow(["Total", round(total_net_area, 1), mat["bricks"]])
    writer.writerow([])
    writer.writerow(["Total Material Required"])
    writer.writerow(["Bricks (Nos)", mat["bricks"]])
    writer.writerow(["Cement (bags)", round(mat["cement_bags"], 1)])
    writer.writerow(["Sand (cu.ft)", round(mat["sand_volume_cuft"], 1)])
    writer.writerow(["Cladding area (sqft)", round(mat["cladding_area_sqft"])])
    writer.writerow(["Brickwork (working days)", round(mat["brick_working_days"], 1)])
    writer.writerow(["Cladding (working days)", round(mat["cladding_working_days"], 1)])
    writer.writerow(["Total (working days)", round(mat["working_days"], 1)])
    return buf.getvalue()


def send_report_email(report: dict, recipients: list[str] | None = None, smtp_client=None) -> list[str]:
    """Sends the report to `recipients` (defaults to REPORT_RECIPIENTS from
    the environment). `smtp_client` is dependency-injected the same way
    pace_prediction.py injects its Groq client -- unit-testable with a fake
    SMTP object, no real network call or mailbox needed. Returns the actual
    recipient list used, so a caller with none configured gets a clear
    error rather than a silent no-op send."""
    to = recipients if recipients is not None else _env_recipients()
    if not to:
        raise RuntimeError("No recipients configured -- set REPORT_RECIPIENTS in backend/.env or pass recipients=")

    host = os.getenv("SMTP_HOST")
    port = int(os.getenv("SMTP_PORT", "587"))
    username = os.getenv("SMTP_USERNAME")
    password = os.getenv("SMTP_PASSWORD")
    if not (host and username and password):
        raise RuntimeError("SMTP_HOST, SMTP_USERNAME, and SMTP_PASSWORD must be set in backend/.env")

    msg = MIMEMultipart("mixed")
    msg["Subject"] = f'Project Report — {report["project_name"]}'
    msg["From"] = username
    msg["To"] = ", ".join(to)
    msg.attach(MIMEText(render_report_html(report), "html"))

    csv_part = MIMEApplication(render_materials_csv(report).encode("utf-8"), _subtype="csv")
    safe_name = report["project_name"].rsplit(".", 1)[0].replace(" ", "_")
    csv_part.add_header("Content-Disposition", "attachment", filename=f"{safe_name}-materials.csv")
    msg.attach(csv_part)

    if smtp_client is not None:
        smtp_client.send_message(msg)
        return to

    # Belt-and-suspenders on top of the constructor's own timeout=: live
    # testing hit a real case where smtplib.SMTP()'s connect hung well past
    # its own 20s timeout (repeated attempts against the same host went from
    # a clean, fast 535 rejection to an indefinite hang -- looked like a
    # soft rate-limit/tarpit kicking in after several failed auths in a
    # short window, not a bug in this call itself). socket.setdefaulttimeout
    # is the one guard that still applies even if a future smtplib/SSL
    # internal call path doesn't propagate the per-call timeout correctly --
    # without this, a stuck send can block a request thread forever.
    previous_default_timeout = socket.getdefaulttimeout()
    socket.setdefaulttimeout(25)
    try:
        with smtplib.SMTP(host, port, timeout=20) as server:
            server.starttls()
            server.login(username, password)
            server.send_message(msg)
    finally:
        socket.setdefaulttimeout(previous_default_timeout)
    return to
