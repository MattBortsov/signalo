"""Phase 3 schema tests — User, Subscription, DeliveryQueue, DeliveryLog ORM models.

Tests run without a live DB (ORM metadata introspection only).
"""
from sqlalchemy import UniqueConstraint
from sqlalchemy.dialects.postgresql import ARRAY


def test_all_phase3_models_importable():
    from shared.models import User, Subscription, DeliveryQueue, DeliveryLog  # noqa: F401
    assert User is not None
    assert Subscription is not None
    assert DeliveryQueue is not None
    assert DeliveryLog is not None


def test_phase3_table_names():
    from shared.models import User, Subscription, DeliveryQueue, DeliveryLog
    assert User.__tablename__ == "users"
    assert Subscription.__tablename__ == "subscriptions"
    assert DeliveryQueue.__tablename__ == "delivery_queue"
    assert DeliveryLog.__tablename__ == "delivery_log"


def test_subscription_array_columns():
    from shared.models import Subscription
    table = Subscription.__table__
    array_cols = ["include_keywords", "exclude_keywords", "skills", "locations", "work_formats", "seniority_levels"]
    for col_name in array_cols:
        col = table.c[col_name]
        assert type(col.type).__name__ == "ARRAY", f"{col_name} expected ARRAY, got {type(col.type).__name__}"


def test_delivery_log_unique_constraint():
    from shared.models import DeliveryLog
    table_args = DeliveryLog.__table_args__
    uq = None
    for arg in table_args:
        if isinstance(arg, UniqueConstraint) and arg.name == "uq_delivery_log_user_vacancy":
            uq = arg
            break
    assert uq is not None, "UniqueConstraint uq_delivery_log_user_vacancy not found on DeliveryLog"
    col_names = {c.name for c in uq.columns}
    assert col_names == {"user_id", "vacancy_id"}


def test_subscription_unique_constraint_per_user():
    from shared.models import Subscription
    table_args = Subscription.__table_args__
    uq = None
    for arg in table_args:
        if isinstance(arg, UniqueConstraint) and arg.name == "uq_subscriptions_user_profile_name":
            uq = arg
            break
    assert uq is not None, "UniqueConstraint uq_subscriptions_user_profile_name not found on Subscription"
    col_names = {c.name for c in uq.columns}
    assert col_names == {"user_id", "profile_name"}
