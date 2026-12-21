from getpass import GetPassWarning
from hashlib import sha256
from types import SimpleNamespace
from unittest.mock import Mock
from uuid import uuid4
from warnings import warn

import pytest
from pydantic import ValidationError

from app.cli import create_admin
from app.core.auth_security import AuthError
from app.schemas.organisations import (
    LocationPatch,
    OrganisationCreate,
    VerificationRequest,
)
from app.services.organisations import VERIFICATION_TRANSITIONS, verification_digest


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"latitude": None},
        {"longitude": "NaN"},
        {"latitude": "4.1234567"},
        {"latitude": 91},
        {"address_private": " "},
        {"organisation_id": str(uuid4())},
    ],
)
def test_location_patch_rejects_invalid_payloads(body):
    with pytest.raises(ValidationError):
        LocationPatch.model_validate(body)


def test_organisation_and_verification_validation():
    with pytest.raises(ValidationError):
        OrganisationCreate.model_validate({"name": "Synthetic", "type": "ADMIN"})
    with pytest.raises(ValidationError):
        VerificationRequest.model_validate(
            {
                "action": "APPROVE",
                "expected_status": "PENDING",
                "expected_version": 0,
                "reason": "arbitrary user-supplied text",
            }
        )
    assert ("VERIFIED", "REJECT") not in VERIFICATION_TRANSITIONS
    payload = VerificationRequest(
        action="APPROVE",
        expected_status="PENDING",
        expected_version=0,
        reason="REVIEW_COMPLETED",
    )
    org = uuid4()
    assert verification_digest(org, payload) == verification_digest(
        org, payload.model_copy()
    )
    assert verification_digest(org, payload) != verification_digest(uuid4(), payload)
    assert verification_digest(org, payload) != verification_digest(
        org, payload.model_copy(update={"expected_version": 1})
    )
    assert verification_digest(org, payload) != verification_digest(
        org, payload.model_copy(update={"reason": "POLICY_CONCERN"})
    )


@pytest.mark.parametrize(
    "case", ["success", "too-short", "duplicate", "mismatch", "no-tty"]
)
def test_cli_password_prompt_and_sanitized_output(monkeypatch, capsys, case):
    password = "seven77" if case == "too-short" else "Demo123!"
    database = SimpleNamespace(engine=SimpleNamespace(dispose=Mock()))
    target = Mock(return_value=database)
    response = SimpleNamespace(id=uuid4())
    provision = Mock(return_value=response)
    prompt = Mock(
        side_effect=[
            password,
            "other synthetic password" if case == "mismatch" else password,
        ]
    )
    if case == "duplicate":
        provision.side_effect = AuthError(409, "EMAIL_CONFLICT", "Duplicate details.")
    if case == "no-tty":
        prompt.side_effect = lambda _message, *, echo_char: warn(
            "No private prompt", GetPassWarning, stacklevel=2
        )
    monkeypatch.setattr(create_admin, "getpass", prompt)
    monkeypatch.setattr(create_admin, "local_database", target)
    monkeypatch.setattr(create_admin, "provision_admin", provision)
    status = create_admin.main(
        ["--email", " Fixture.Admin@EXAMPLE.INVALID ", "--display-name", "Synthetic"]
    )
    stdout, stderr = capsys.readouterr()
    assert password not in stdout + stderr
    assert prompt.call_count == (1 if case == "no-tty" else 2)
    assert all(call.kwargs == {"echo_char": "*"} for call in prompt.call_args_list)
    assert status == (0 if case == "success" else 1)
    if case in {"success", "duplicate"}:
        assert provision.call_args.args[1].email == "fixture.admin@example.invalid"
        assert database.engine.dispose.call_count == 1
    else:
        target.assert_not_called()


@pytest.mark.parametrize("value", [None, -1, 1.5, "1", True, 2**32])
def test_verification_version_rejects_invalid_json_values(value):
    with pytest.raises(ValidationError):
        VerificationRequest(
            action="APPROVE",
            expected_status="PENDING",
            expected_version=value,
            reason="REVIEW_COMPLETED",
        )


def test_omitted_verification_version_preserves_legacy_fingerprint():
    org = uuid4()
    data = VerificationRequest(
        action="APPROVE", expected_status="PENDING", reason="REVIEW_COMPLETED"
    )
    legacy = f"{org}:APPROVE:PENDING:REVIEW_COMPLETED".encode("ascii")
    assert verification_digest(org, data) == sha256(legacy).digest()
    assert verification_digest(
        org, data.model_copy(update={"expected_version": 0})
    ) != (sha256(legacy).digest())


def test_cli_needs_the_local_development_database(monkeypatch):
    database_settings = SimpleNamespace(
        host="127.0.0.1", port=3306, name="foodbridge_test", user="foodbridge_test"
    )
    monkeypatch.setattr(create_admin, "DatabaseSettings", lambda: database_settings)
    with pytest.raises(AuthError) as rejected:
        create_admin.local_database()
    assert rejected.value.status == 403


def test_admin_provisioning_accepts_a_regular_email(monkeypatch):
    data = create_admin.NewAccount.model_validate(
        {
            "email": "admin@example.com",
            "display_name": "Admin fixture",
            "password": "admin CLI password fixture",
        }
    )
    database = Mock()
    create = Mock()
    monkeypatch.setattr(create_admin, "create_account", create)
    result = create_admin.provision_admin(database, data, hosted=True)
    assert result is create.return_value
    create.assert_called_once()
    args, kwargs = create.call_args
    assert args[0] is database and args[2] is data
    assert kwargs == {"role": "ADMIN", "event": "HOSTED_ADMIN_CREATED"}
