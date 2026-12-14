from app.core.config import sqlalchemy_url


def test_bare_postgres_urls_use_the_psycopg3_driver():
    assert sqlalchemy_url("postgresql://u:p@h:5432/d") == "postgresql+psycopg://u:p@h:5432/d"
    assert sqlalchemy_url("postgres://u:p@h/d") == "postgresql+psycopg://u:p@h/d"


def test_other_urls_are_left_alone():
    assert sqlalchemy_url("postgresql+psycopg://u:p@h/d") == "postgresql+psycopg://u:p@h/d"
    assert sqlalchemy_url("sqlite:///:memory:") == "sqlite:///:memory:"
