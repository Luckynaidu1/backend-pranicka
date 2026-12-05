# Deprecated package

All new code belongs outside `app/modules/`.

| Old import | Canonical |
|------------|-----------|
| `app.modules.hotel.application.*` | `app.platform.hotel.services.*` |
| `app.modules.platform.*` | `app.identity.*` |
| `app.modules.admin.*` | `app.admin.*` |

Shims remain for backwards compatibility until imports are fully migrated.