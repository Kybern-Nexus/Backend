"""Branded HTML email template matching MartsPlaza's colour theme."""

from html import escape
import re

_URL_RE = re.compile(r"(https?://[^\s<>\"']+)")


def _default_cta_label(subject: str, url: str) -> str:
    low = f"{subject} {url}".lower()
    if "verify_receipt=" in low:
        return "Verify receipt"
    if "/orders/" in low or "/seller/orders/" in low or "order" in low:
        return "View order on MartsPlaza"
    if "/messages" in low or "offer" in low or "conversation" in low:
        return "Open conversation"
    if "/seller/payouts" in low or "payout" in low:
        return "View payouts"
    if "reset" in low or "password" in low:
        return "Reset your password"
    if "verify" in low or ("email" in low and "confirm" in low):
        return "Click here to verify email"
    return "Open in MartsPlaza"


def render_martsplaza_email(
    subject: str,
    body: str,
    *,
    cta_url: str | None = None,
    cta_label: str | None = None,
    footer_reason: str = "You're receiving this email because you created an account on MartsPlaza.",
    logo_url: str | None = None,
) -> str:
    """Render a responsive HTML email matching MartsPlaza's approved brand tokens."""
    detected_url = cta_url
    if not detected_url:
        m = _URL_RE.search(body)
        if m:
            detected_url = m.group(1).rstrip(".,;)")

    action_label = cta_label or (_default_cta_label(subject, detected_url) if detected_url else None)

    paragraphs = []
    for block in body.strip().split("\n\n"):
        cleaned = block.strip()
        if not cleaned:
            continue
        if detected_url and cleaned in {detected_url, f"Open {detected_url}"}:
            continue
        lines_html = "<br />".join(
            escape(line).replace(
                escape(detected_url),
                f'<a href="{escape(detected_url, quote=True)}" style="color:#ad5000;word-break:break-all;">{escape(detected_url)}</a>',
            )
            if detected_url
            else escape(line)
            for line in cleaned.splitlines()
        )
        paragraphs.append(
            f'<p style="margin:0 0 16px;font-size:15px;line-height:1.65;color:#1a1a1a;">{lines_html}</p>'
        )

    cta_html = ""
    if detected_url and action_label:
        safe_url = escape(detected_url, quote=True)
        safe_label = escape(action_label)
        cta_html = f"""
        <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="margin:26px 0;">
          <tr>
            <td align="center">
              <a href="{safe_url}" target="_blank" rel="noopener noreferrer"
                 style="display:inline-block;padding:14px 28px;border-radius:10px;background-color:#ad5000;color:#ffffff;font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-size:15px;font-weight:700;text-decoration:none;letter-spacing:0.1px;">
                {safe_label}
              </a>
            </td>
          </tr>
        </table>
        <p style="margin:0 0 6px;font-size:13px;line-height:1.5;color:#68645e;">
          Or copy and paste this link into your browser:
        </p>
        <p style="margin:0 0 20px;font-size:13px;line-height:1.5;word-break:break-all;">
          <a href="{safe_url}" target="_blank" rel="noopener noreferrer" style="color:#ad5000;text-decoration:underline;">{safe_url}</a>
        </p>"""

    safe_subject = escape(subject).replace(
        "MartsPlaza", '<span style="color:#ad5000;">MartsPlaza</span>'
    )
    body_html = "\n".join(paragraphs)
    mark_html = (
        f'<img src="{escape(logo_url, quote=True)}" alt="" width="34" height="24" style="display:inline-block;vertical-align:middle;margin-right:10px;border:0;outline:none;" />'
        if logo_url
        else ""
    )

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1" />
    <title>{escape(subject)}</title>
    <link rel="preconnect" href="https://fonts.googleapis.com" />
    <link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
    <link href="https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap" rel="stylesheet" />
    <style>
      @import url('https://fonts.googleapis.com/css2?family=Plus+Jakarta+Sans:wght@400;500;600;700;800&display=swap');
    </style>
  </head>
  <body style="margin:0;padding:0;background-color:#faf8f5;font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;color:#1a1a1a;">
    <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="background-color:#faf8f5;padding:28px 12px;">
      <tr>
        <td align="center">
          <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="600" style="max-width:600px;width:100%;background-color:#ffffff;border-radius:12px;overflow:hidden;border:1px solid #e8e4df;">
            <tr>
              <td style="background-color:#25261f;border-bottom:3px solid #ad5000;padding:24px 32px;">
                <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%">
                  <tr>
                    <td align="left" valign="middle" style="font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-size:20px;font-weight:800;color:#ffffff;letter-spacing:-0.3px;">
                      {mark_html}<span style="vertical-align:middle;">MartsPlaza</span>
                    </td>
                    <td align="right" valign="middle" style="font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;font-size:13px;line-height:1.4;color:#d5d2c3;font-weight:500;">
                      Your shopping<br />
                      experience made <strong style="color:#e1e28e;font-weight:800;">BETTER</strong>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <tr>
              <td style="padding:36px 36px 28px;font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
                <h1 style="margin:0 0 20px;font-size:21px;line-height:1.35;font-weight:700;color:#1a1a1a;letter-spacing:-0.2px;">
                  {safe_subject}
                </h1>
                {body_html}
                {cta_html}
                <p style="margin:24px 0 4px;font-size:14px;line-height:1.5;color:#1a1a1a;">
                  Happy shopping!
                </p>
                <p style="margin:0;font-size:14px;line-height:1.5;color:#1a1a1a;font-weight:700;">
                  MartsPlaza Team
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:20px 36px 28px;background-color:#faf8f5;border-top:1px solid #e8e4df;text-align:center;font-family:'Plus Jakarta Sans',-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
                <p style="margin:0 0 8px;font-size:12px;line-height:1.5;color:#68645e;">
                  MartsPlaza Inc &nbsp;|&nbsp; 4 Harold Shodipo Crescent, Ikeja
                </p>
                <p style="margin:0 0 8px;font-size:12px;line-height:1.5;color:#68645e;">
                  {escape(footer_reason)}
                </p>
                <p style="margin:0;font-size:12px;line-height:1.5;color:#68645e;">
                  &copy; 2026 MartsPlaza. All rights reserved.
                </p>
              </td>
            </tr>
          </table>
        </td>
      </tr>
    </table>
  </body>
</html>"""
