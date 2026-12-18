from backend.app.config import cors_origins_from_env


def test_default_origin_when_nothing_is_set():
    assert cors_origins_from_env(None, None) == ["http://localhost:5173"]


def test_cors_origins_are_split_and_trimmed():
    assert cors_origins_from_env(" http://a:5173 , http://b:5173,", None) == [
        "http://a:5173",
        "http://b:5173",
    ]


def test_public_url_is_added_once_without_trailing_slash():
    assert cors_origins_from_env(None, "http://192.168.1.20:5173/") == [
        "http://localhost:5173",
        "http://192.168.1.20:5173",
    ]
    assert cors_origins_from_env("http://192.168.1.20:5173", "http://192.168.1.20:5173") == [
        "http://192.168.1.20:5173"
    ]


def test_blank_public_url_is_ignored():
    assert cors_origins_from_env("http://a:5173", "  ") == ["http://a:5173"]
