from app.fitsync_bridge import map_to_fitsync_path


def test_map_list_and_dashboard():
    assert map_to_fitsync_path("/list") == "/"
    assert map_to_fitsync_path("/list/") == "/"
    assert map_to_fitsync_path("/list/api/config") == "/api/config"
    assert map_to_fitsync_path("/dashboard") == "/dashboard"
    assert map_to_fitsync_path("/dashboard/") == "/dashboard"
    assert map_to_fitsync_path("/dashboard/api/config") == "/api/config"
    assert map_to_fitsync_path("/dashboard/static/x.js") == "/static/x.js"
    assert map_to_fitsync_path("/callback") == "/callback"
    assert map_to_fitsync_path("/s115321503/list/api/x") == "/api/x"
    assert map_to_fitsync_path("/s115321503/dashboard") == "/dashboard"
    assert map_to_fitsync_path("/fitsync") == "/"
    assert map_to_fitsync_path("/fitsync/") == "/"
    assert map_to_fitsync_path("/fitsync/dashboard") == "/dashboard"
    assert map_to_fitsync_path("/fitsync/dashboard/") == "/dashboard"
    assert map_to_fitsync_path("/fitsync/api/config") == "/api/config"
    assert map_to_fitsync_path("/s115321503/fitsync/dashboard") == "/dashboard"
    assert map_to_fitsync_path("/") is None
    assert map_to_fitsync_path("/menu") is None
    assert map_to_fitsync_path("/api/health") is None
