def test_create_app_routes():
    from app.main import create_app

    app = create_app()
    paths = {getattr(r, "path", None) for r in app.routes}
    assert "/v1/health" in paths
    assert "/docs" in paths
    assert "/openapi.json" in paths
    assert "/api/hotel/v1/properties" in paths or any(
        p and p.endswith("/properties") and "hotel" in p for p in paths
    )