# EmailJS — invitation (`name`, `time`, `message`, `token`)

## Variables to add in EmailJS

| Variable | Send from app / API |
|----------|---------------------|
| `to_email` | Invitee email |
| `name` | Owner name |
| `time` | `expires_label` (e.g. `08 Dec 2026, 12:00 UTC`) |
| `token` | Raw token from `accept_url` query (`?token=THIS_PART`) |
| `invite_url` | Full URL — API field `accept_url` on `POST /invitations` |
| `message` | Short line, e.g. org + product (optional) |

**Where the token comes from**

After `POST /api/admin/v1/invitations` (deploy with `accept_url` in response):

```json
{
  "accept_url": "http://localhost:5001/invitation?token=Ab12cd34..."
}
```

- **`invite_url`** = `accept_url` (send as-is to EmailJS)
- **`token`** = parse query param `token` from `accept_url`, or add API field later

Example parse (JavaScript):

```javascript
const url = new URL(acceptUrl);
const token = url.searchParams.get('token');
```

## EmailJS template

1. **Subject:** `You're invited to Lucky`
2. **To:** `{{to_email}}`
3. **HTML:** paste [`invitation-template.html`](./invitation-template.html)

## Test JSON (Playground)

```json
{
  "to_email": "customer@gmail.com",
  "name": "Lakshmi Prasann",
  "time": "08 Dec 2026, 12:00 UTC",
  "token": "paste-token-from-api-here",
  "invite_url": "http://localhost:5001/invitation?token=paste-token-from-api-here",
  "message": "You've been invited to set up Shamballi Hotels on Hotel as Organization admin."
}
```

## API env

Set on **local** `platform-api/api/.env` and on **Railway** (dev-api).

**Local:** prefer `SMTP_INVITATIONS_ENABLED=true` — Gmail SMTP sets the real **To:** to the email from the invite form. Server-side EmailJS often returns **403** until [Security → Hybrid / non-browser API](https://dashboard.emailjs.com/admin/account/security) is enabled.

**Railway:** if port 587 is blocked, use EmailJS with Hybrid + private key and `SMTP_INVITATIONS_ENABLED=false`.

```env
INVITE_PUBLIC_BASE_URL=https://your-admin-host/invitation

SMTP_INVITATIONS_ENABLED=true

EMAILJS_ENABLED=true
EMAILJS_SERVICE_ID=service_rjzhugk
EMAILJS_TEMPLATE_ID=template_xxxxxxxx
EMAILJS_PUBLIC_KEY=your_public_key
EMAILJS_PRIVATE_KEY=your_private_key
```

- **Service ID:** EmailJS → Email Services → `service_rjzhugk` (Gmail_API).
- **Template ID:** Email Services → your template → ID looks like `template_xxxx` (not the display name). If you only see `__ejs-test-mail-service__` in history, open the template in the dashboard and copy the real **Template ID**.
- **Keys:** Account → API keys → Public Key (`user_id` in API) and **Private Key** (enable “Allow server-side requests” / strict mode, then add `EMAILJS_PRIVATE_KEY`).

The API sends invites via `POST https://api.emailjs.com/api/v1.0/email/send` and returns `email_delivery: "emailjs"` on success.

### Verify configuration

1. Fill **all** of `EMAILJS_*` in `platform-api/api/.env` (private key is required for server-side send).
2. Restart the API.
3. `GET http://localhost:8080/health` should show:
   - `invitation_email_provider`: `"emailjs"`
   - `emailjs_invitations_ready`: `true`
   - `emailjs_config_missing`: `[]`
4. Template **To Email** must be `{{to_email}}` or `{{email}}` — **not** a fixed Gmail address. If To is hardcoded, every invite goes to that inbox instead of the form field.

5. If admin shows **Invitation email sent** but nothing arrives: open **EmailJS → Email History**. No row = API did not reach EmailJS (check `email_send_error` / `email_delivery` on `POST /invitations`). Row **Sent** = check spam; Gmail service is the connected inbox.

6. Or run a test send:

```bash
cd platform-api/api
python3 scripts/test_emailjs_invitation.py your-email@gmail.com
```