from html import escape


def build_invitation_subject(*, organization_name: str, product_label: str) -> str:
    return f"You're invited to {organization_name} on Lucky ({product_label})"


def build_invitation_html(
    *,
    organization_name: str,
    owner_name: str,
    product_label: str,
    role_label: str,
    accept_url: str,
    expires_label: str,
) -> str:
    """Hospixo-style light card (matches admin portal tone)."""
    org = escape(organization_name)
    owner = escape(owner_name)
    product = escape(product_label)
    role = escape(role_label)
    url = escape(accept_url, quote=True)

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>Organization invitation</title>
</head>
<body style="margin:0;padding:24px;background:#F4F6FB;font-family:Inter,Segoe UI,Roboto,sans-serif;color:#1E293B;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:520px;margin:0 auto;">
    <tr>
      <td style="background:#ffffff;border:1px solid #E2E8F0;border-radius:12px;padding:28px;box-shadow:0 8px 24px rgba(15,23,42,0.06);">
        <p style="margin:0 0 8px;font-size:13px;font-weight:600;color:#3354F4;letter-spacing:0.04em;text-transform:uppercase;">Lucky Admin</p>
        <h1 style="margin:0 0 12px;font-size:22px;font-weight:700;">You're invited</h1>
        <p style="margin:0 0 16px;font-size:15px;line-height:1.5;color:#475569;">
          Hi {owner}, you've been invited to set up <strong>{org}</strong> on <strong>{product}</strong> as <strong>{role}</strong>.
        </p>
        <p style="margin:0 0 20px;font-size:14px;line-height:1.5;color:#64748B;">
          Click below to review your invitation details and continue setup. This link expires on {escape(expires_label)}.
        </p>
        <a href="{url}" style="display:inline-block;background:#3354F4;color:#ffffff;text-decoration:none;font-weight:600;font-size:15px;padding:12px 20px;border-radius:8px;">
          View invitation
        </a>
        <p style="margin:24px 0 0;font-size:12px;color:#94A3B8;word-break:break-all;">
          If the button doesn't work, copy this link:<br />{url}
        </p>
      </td>
    </tr>
  </table>
</body>
</html>"""