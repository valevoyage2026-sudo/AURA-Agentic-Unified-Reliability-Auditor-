"""Organizations and users: every person belongs to exactly one organization."""

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import crud
from app.db.models import Base


@pytest.fixture()
def db():
    eng = create_engine("sqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(bind=eng)
    session = sessionmaker(bind=eng)()
    yield session
    session.close()


def test_create_and_get_organization(db):
    org = crud.create_organization(db, "acme-insurance", "Acme Insurance", accent_color="#3f8a2f")
    assert crud.get_organization(db, "acme-insurance").name == "Acme Insurance"
    assert org.policy_pack == "registrar" and org.active is True


@pytest.mark.parametrize("bad", ["A", "Has Space", "UPPER", "-lead", "x" * 65])
def test_invalid_org_id_rejected(db, bad):
    with pytest.raises(ValueError):
        crud.create_organization(db, bad, "Name")


def test_duplicate_org_unknown_pack_and_empty_name_rejected(db):
    crud.create_organization(db, "org-a", "Org A")
    with pytest.raises(ValueError):
        crud.create_organization(db, "org-a", "Again")
    with pytest.raises(ValueError):
        crud.create_organization(db, "org-b", "Org B", policy_pack="unknown")
    with pytest.raises(ValueError):
        crud.create_organization(db, "org-c", "   ")


def test_user_belongs_to_one_org_with_a_role(db):
    crud.create_organization(db, "org-a", "Org A")
    user = crud.create_user(db, "Rev@Example.com", "Rae Reviewer", "reviewer", "org-a")
    assert user.email == "rev@example.com" and user.org_id == "org-a" and user.role == "reviewer"
    assert crud.get_user_by_email(db, "REV@example.com").id == user.id


def test_user_requires_existing_active_org_valid_role_and_unique_email(db):
    with pytest.raises(ValueError):
        crud.create_user(db, "a@example.com", "A", "user", "missing-org")
    crud.create_organization(db, "org-a", "Org A")
    with pytest.raises(ValueError):
        crud.create_user(db, "a@example.com", "A", "officer", "org-a")
    with pytest.raises(ValueError):
        crud.create_user(db, "not-an-email", "A", "user", "org-a")
    crud.create_user(db, "a@example.com", "A", "user", "org-a")
    crud.create_organization(db, "org-b", "Org B")
    with pytest.raises(ValueError):
        crud.create_user(db, "a@example.com", "A2", "user", "org-b")


def test_users_are_listed_per_org(db):
    crud.create_organization(db, "org-a", "Org A")
    crud.create_organization(db, "org-b", "Org B")
    crud.create_user(db, "a1@example.com", "A1", "user", "org-a")
    crud.create_user(db, "b1@example.com", "B1", "reviewer", "org-b")
    assert [u.email for u in crud.list_users(db, "org-a")] == ["a1@example.com"]
    assert [u.email for u in crud.list_users(db, "org-b")] == ["b1@example.com"]


def test_default_org_is_created_once(db):
    first = crud.ensure_default_org(db)
    assert crud.ensure_default_org(db).org_id == first.org_id == "default"
