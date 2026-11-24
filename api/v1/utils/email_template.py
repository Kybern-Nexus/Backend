"""Branded HTML email template matching MartsPlaza's colour theme."""

from html import escape
import re

_URL_RE = re.compile(r"(https?://[^\s<>\"']+)")


def _default_cta_label(subject: str, url: str) -> str:
    low = f"{subject} {url}".lower()
    if "verify" in low or "confirm" in low:
        return "Click here to verify email"
    if "reset" in low or "password" in low:
        return "Reset your password"
    if "order" in low:
        return "View order on MartsPlaza"
    return "Open in MartsPlaza"


def render_martsplaza_email(
    subject: str,
    body: str,
    *,
    cta_url: str | None = None,
    cta_label: str | None = None,
    footer_reason: str = "You're receiving this email because you created an account on MartsPlaza",
) -> str:
    """Render a responsive HTML email matching the MartsPlaza brand template."""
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
        if detected_url and cleaned == detected_url:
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
            f'<p style="margin:0 0 16px;font-size:15px;line-height:1.6;color:#2b2b2b;">{lines_html}</p>'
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
                 style="display:inline-block;padding:14px 28px;border-radius:8px;background:linear-gradient(90deg,#ad5000 0%,#d95816 65%,#b99b00 100%);background-color:#ad5000;color:#ffffff;font-size:15px;font-weight:700;text-decoration:none;letter-spacing:0.1px;">
                {safe_label}
              </a>
            </td>
          </tr>
        </table>
        <p style="margin:0 0 8px;font-size:14px;line-height:1.5;color:#3f3f46;">
          Or copy and paste this link into your browser:
        </p>
        <p style="margin:0 0 20px;font-size:13px;line-height:1.5;word-break:break-all;">
          <a href="{safe_url}" target="_blank" rel="noopener noreferrer" style="color:#2563eb;text-decoration:underline;">{safe_url}</a>
        </p>"""

    safe_subject = escape(subject).replace(
        "MartsPlaza", '<span style="color:#ad5000;">MartsPlaza</span>'
    )
    body_html = "\n".join(paragraphs)

    return f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width,initial-scale=1" />
    <title>{escape(subject)}</title>
  </head>
  <body style="margin:0;padding:0;background-color:#f4f3ef;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;">
    <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%" style="background-color:#f4f3ef;padding:24px 12px;">
      <tr>
        <td align="center">
          <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="600" style="max-width:600px;width:100%;background-color:#ffffff;border-radius:8px;overflow:hidden;border:1px solid #e7e5df;">
            <tr>
              <td style="background:linear-gradient(120deg,#ad5000 0%,#d95816 58%,#ea7b2e 100%);background-color:#ad5000;padding:28px 32px;">
                <table role="presentation" cellspacing="0" cellpadding="0" border="0" width="100%">
                  <tr>
                    <td align="left" valign="middle" style="font-size:20px;font-weight:800;color:#ffffff;letter-spacing:-0.2px;">
                      <span style="color:#c8e600;font-weight:900;margin-right:6px;">MP</span>MartsPlaza
                    </td>
                    <td align="right" valign="middle" style="font-size:15px;line-height:1.35;color:#ffffff;font-weight:400;">
                      Your shopping<br />
                      experience made <strong style="color:#d4e157;font-weight:800;">BETTER</strong>
                    </td>
                  </tr>
                </table>
              </td>
            </tr>
            <tr>
              <td style="padding:36px 36px 28px;">
                <h1 style="margin:0 0 22px;font-size:20px;line-height:1.35;font-weight:700;color:#1c1917;">
                  {safe_subject}
                </h1>
                {body_html}
                {cta_html}
                <p style="margin:24px 0 4px;font-size:14px;line-height:1.5;color:#2b2b2b;">
                  Happy shopping!
                </p>
                <p style="margin:0;font-size:14px;line-height:1.5;color:#2b2b2b;font-weight:600;">
                  MartsPlaza Team
                </p>
              </td>
            </tr>
            <tr>
              <td style="padding:20px 36px 28px;border-top:1px solid #e7e5df;text-align:center;">
                <p style="margin:0 0 12px;font-size:13px;line-height:1.5;color:#57534e;">
                  MartsPlaza Inc &nbsp;|&nbsp; 4 Harold Shodipo Crescent, Ikeja
                </p>
                <p style="margin:0 0 12px;font-size:13px;line-height:1.5;color:#57534e;">
                  {escape(footer_reason)}
                </p>
                <p style="margin:0;font-size:13px;line-height:1.5;color:#57534e;">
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
