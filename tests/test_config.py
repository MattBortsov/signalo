def test_admin_ids_parses_csv(settings_factory):
    s = settings_factory(ADMIN_USER_IDS="100,200,300")
    assert s.admin_ids == [100, 200, 300]


def test_admin_ids_empty(settings_factory):
    s = settings_factory(ADMIN_USER_IDS="")
    assert s.admin_ids == []


def test_admin_ids_strips_whitespace(settings_factory):
    s = settings_factory(ADMIN_USER_IDS=" 1 ,  2,3 ")
    assert s.admin_ids == [1, 2, 3]


def test_is_production_true(settings_factory):
    s = settings_factory(ENV="production")
    assert s.is_production is True


def test_is_production_case_insensitive(settings_factory):
    s = settings_factory(ENV="Production")
    assert s.is_production is True


def test_is_production_false_for_development(settings_factory):
    s = settings_factory(ENV="development")
    assert s.is_production is False


def test_required_env_vars_present(settings_factory):
    s = settings_factory()
    assert hasattr(s, "database_url")
    assert hasattr(s, "redis_url")
    assert hasattr(s, "telegram_bot_token")
    assert hasattr(s, "admin_user_ids")
    assert hasattr(s, "operator_chat_id")
    assert hasattr(s, "env")
