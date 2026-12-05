# Hotel guest ID photos → S3 (`pranika`)

| Setting | Value |
|--------|--------|
| AWS account | `706444485121` |
| Region | `ap-southeast-2` (Sydney) |
| Bucket | `pranika` |
| Object prefix (dev) | `dev/hotel/id-proofs/` |

API env vars live in `api/.env` (see `api/.env.example`).

## IAM (minimum for the API)

Attach to the **IAM user or role** the API runs as (not only the console SSO role):

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "HotelIdProofsDev",
      "Effect": "Allow",
      "Action": ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"],
      "Resource": "arn:aws:s3:::pranika/dev/hotel/id-proofs/*"
    },
    {
      "Sid": "HotelIdProofsListBucket",
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": "arn:aws:s3:::pranika",
      "Condition": {
        "StringLike": { "s3:prefix": ["dev/hotel/id-proofs/*"] }
      }
    }
  ]
}
```

`AccountFullAccessRole` in the console is **not** automatically used by a local FastAPI process. The API needs keys or a named CLI profile.

## Local API credentials

**Option A — SSO profile (recommended)**

```bash
aws configure sso   # once, pick account 706444485121, region ap-southeast-2
aws sso login --profile YOUR_PROFILE
```

In `api/.env`:

```env
AWS_PROFILE=YOUR_PROFILE
AWS_REGION=ap-southeast-2
AWS_S3_BUCKET=pranika
AWS_S3_PREFIX=dev/
S3_ID_PROOF_ENABLED=true
S3_ID_PROOF_FALLBACK_ON_ERROR=false
```

**Option B — access keys**

Create an IAM user with the policy above, then:

```env
AWS_ACCESS_KEY_ID=...
AWS_SECRET_ACCESS_KEY=...
AWS_REGION=ap-southeast-2
AWS_S3_BUCKET=pranika
AWS_S3_PREFIX=dev/
```

Restart: `platform-api/./scripts/dev.sh`

## Quick test (must use **lucky** keys from `api/.env`, not console SSO)

```bash
cd platform-api/api && source .venv/bin/activate
export $(grep -E '^AWS_(ACCESS_KEY_ID|SECRET_ACCESS_KEY|REGION)=' .env | xargs)
aws s3 cp /tmp/test.txt s3://pranika/dev/hotel/id-proofs/_smoke/test.txt
```

In the S3 console, open prefix **`dev/hotel/id-proofs/`** (not only `dev/`).

API object keys look like:

`dev/hotel/id-proofs/<property-id>/<guest-id>/<uuid>-<filename>.png`

A flat file such as `dev/hotel/id-proofs/Screenshot....png` is usually a **manual** console upload; the app uses the nested path above.

Until `lucky` has `PutObject`, check-in stores images in the **database** (`S3_ID_PROOF_FALLBACK_ON_ERROR=true`), so the bucket will not update.

If user policy is hard to apply, add `docs/iam/pranika-bucket-policy-allow-lucky.json` on bucket **pranika** (Permissions → Bucket policy).

If that works, the API uploads should work with the same credentials.