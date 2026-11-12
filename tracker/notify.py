"""Builds and sends the alert email (Gmail SMTP with an app password)."""
from __future__ import annotations

import html
import smtplib
from email.message import EmailMessage

TIER_COLOR = {"Strong": "#1b7f3b", "Possible": "#a66300"}


def _job_html(j) -> str:
    meta = " · ".join(x for x in [j.company, "; ".join(j.all_locations()[:2]), j.posted] if x)
    flags = (
        f'<div style="color:#a33;font-size:13px;margin-top:2px">⚠ {html.escape(", ".join(j.flags))}</div>'
        if j.flags
        else ""
    )
    kw = html.escape(", ".join(j.keywords[:10])) or "—"
    return (
        f'<div style="border-left:4px solid {TIER_COLOR.get(j.tier, "#888")};'
        f'padding:6px 10px;margin:12px 0">'
        f'<a href="{html.escape(j.url)}" style="font-size:16px;font-weight:600;color:#0b57d0;'
        f'text-decoration:none">{html.escape(j.title)}</a>'
        f'<div style="font-size:14px;color:#222;margin-top:2px">{html.escape(meta)}</div>'
        f'<div style="font-size:13px;color:#555;margin-top:2px">Matched: {kw}</div>{flags}</div>'
    )


def _job_text(j) -> str:
    lines = [f"- {j.title} — {j.company} ({'; '.join(j.all_locations()[:2])})", f"  {j.url}"]
    lines.append(f"  Matched: {', '.join(j.keywords[:10]) or '-'}")
    if j.flags:
        lines.append(f"  Flags: {', '.join(j.flags)}")
    return "\n".join(lines)


def _sorted(jobs):
    order = {"Strong": 0, "Possible": 1}
    return sorted(jobs, key=lambda j: (order.get(j.tier, 2), -j.score, j.company))


def build_digest(new_jobs, already_open, *, found_at, repo_url="", health_events=None,
                 failing_sources=None, baseline=False, cap=60):
    health_events = health_events or []
    new_jobs, already_open = _sorted(new_jobs), _sorted(already_open)

    if baseline:
        subject = f"Internship tracker is live: {len(already_open)} matching roles open right now"
    elif new_jobs:
        top = new_jobs[0]
        more = f" (+{len(new_jobs) - 1} more)" if len(new_jobs) > 1 else ""
        subject = f"🔔 New intern role: {top.company} – {top.title}{more}"
    elif already_open:
        subject = f"Tracker: {len(already_open)} open roles at newly added companies"
    else:
        subject = "Tracker: a job source needs attention"
    subject = subject[:150]

    h = ['<div style="font-family:Arial,Helvetica,sans-serif;max-width:640px">']
    t = []
    if new_jobs:
        h.append(f'<p style="font-size:14px;color:#333">Spotted {found_at}. Open the link and apply early.</p>')
        for tier in ("Strong", "Possible"):
            group = [j for j in new_jobs if j.tier == tier]
            if group:
                h.append(f'<h3 style="margin:18px 0 4px;color:{TIER_COLOR[tier]}">{tier} match ({len(group)})</h3>')
                h += [_job_html(j) for j in group]
                t.append(f"{tier.upper()} MATCH ({len(group)})")
                t += [_job_text(j) for j in group]
    if already_open:
        shown = already_open[:cap]
        label = "Open right now" if baseline else "Already open at newly added companies"
        h.append(f'<h3 style="margin:22px 0 4px;color:#333">{label} ({len(already_open)})</h3>')
        if baseline:
            h.append(
                '<p style="font-size:13px;color:#555">This is the starting snapshot. From now on you '
                "only get an email when a new matching posting appears.</p>"
            )
        h += [_job_html(j) for j in shown]
        t.append(f"{label.upper()} ({len(already_open)})")
        t += [_job_text(j) for j in shown]
        if len(already_open) > cap:
            h.append(f'<p style="font-size:13px">…and {len(already_open) - cap} more in jobs.csv.</p>')
    for kind, name, err in health_events:
        if kind == "broken":
            msg = f"Source stopped working: {name} ({err[:140]})"
        else:
            msg = f"Source working again: {name}"
        h.append(f'<p style="font-size:13px;color:#a33">{html.escape(msg)}</p>')
        t.append(msg)
    if baseline and failing_sources:
        msg = "Sources that could not be read on this first run: " + ", ".join(failing_sources)
        h.append(f'<p style="font-size:13px;color:#a33">{html.escape(msg)}</p>')
        t.append(msg)
    if repo_url:
        h.append(
            f'<p style="font-size:12px;color:#777;margin-top:24px">Tracker: '
            f'<a href="{html.escape(repo_url)}/blob/main/data/jobs.csv">jobs.csv</a> · '
            f'<a href="{html.escape(repo_url)}/actions">runs</a></p>'
        )
        t.append(f"Tracker: {repo_url}/blob/main/data/jobs.csv")
    h.append("</div>")
    return subject, "\n\n".join(t), "\n".join(h)


def send(subject, text, html_body, *, user, password, to):
    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = f"Internship Tracker <{user}>"
    msg["To"] = to
    msg.set_content(text or subject)
    msg.add_alternative(html_body, subtype="html")
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=30) as s:
        s.login(user, password)
        s.send_message(msg)
