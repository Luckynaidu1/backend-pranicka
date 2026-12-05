# Layout (aligned with `hospixo-backend`)

```text
app/
├── main.py
├── api/v1/                  # API composition (`router.py`, `administration.py`)
├── bootstrap/routes.py      # legacy + enterprise prefix mounting
├── core/
├── middleware/
├── db/                      # base, session, models/, model_registry.py
├── infrastructure/          # email, security, jobs
├── platform/                # cross-cutting product platform
│   ├── identity/auth/       # JWT IAM
│   ├── identity/audit.py, sync.py
│   ├── tenancy/
│   ├── access/
│   ├── administration/      # accounts + admin portal auth
│   └── invitations/
├── domains/                 # vertical products
│   ├── hotel/
│   ├── restaurant/
│   ├── hospital/
│   └── school/
├── shared/
└── modules/                 # deprecated shims
```

Reference: `/Users/gorsarevanth/Documents/GitHub/hospixo-backend`