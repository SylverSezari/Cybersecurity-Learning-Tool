from collections.abc import Awaitable, Callable

import pytest
from httpx import AsyncClient
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

import account_helpers
from config import settings
import models

# Test Accounts


## Test get_all_accounts
# Check that admins can list seeded accounts, while missing and regular-user tokens fail.


@pytest.mark.anyio
async def test_get_all_accounts_returns_accounts_to_admin(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # An admin can list all accounts, with password hashes omitted from responses.
    first_account = await test_account_factory("first_account")
    second_account = await test_account_factory("second_account")

    response = await client.get("/api/accounts", headers=admin_auth_headers)

    assert response.status_code == 200
    assert {account["id"] for account in response.json()} == {
        first_account["id"],
        second_account["id"],
    }
    assert all("password_hash" not in account for account in response.json())


@pytest.mark.anyio
async def test_get_all_accounts_rejects_missing_token(client: AsyncClient):
    # Listing accounts without a valid bearer token is unauthorized.
    response = await client.get("/api/accounts")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired authentication token"


@pytest.mark.anyio
async def test_get_all_accounts_rejects_regular_user(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
):
    # A valid user token cannot access the admin-only account list.
    response = await client.get("/api/accounts", headers=user_auth_headers)

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin privileges required"


## Test validate_session
# Check active admin/user sessions, missing credentials, and tokens for deleted accounts.


@pytest.mark.anyio
async def test_validate_session_accepts_admin_token(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    # A valid admin token represents an active session.
    response = await client.get("/api/accounts/session", headers=admin_auth_headers)

    assert response.status_code == 200
    assert response.json() == {"valid": True, "role": "admin"}


@pytest.mark.anyio
async def test_validate_session_accepts_existing_user_token(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
):
    # A user's session remains valid while the corresponding account exists.
    response = await client.get("/api/accounts/session", headers=user_auth_headers)

    assert response.status_code == 200
    assert response.json() == {"valid": True, "role": "user"}


@pytest.mark.anyio
async def test_validate_session_rejects_missing_token(client: AsyncClient):
    # Session validation requires an authenticated request.
    response = await client.get("/api/accounts/session")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired authentication token"


@pytest.mark.anyio
async def test_validate_session_rejects_deleted_user_account(
    client: AsyncClient,
    db_session: AsyncSession,
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # A signed user token is invalidated when its account no longer exists.
    account = await test_account_factory("deleted_user")
    login_response = await client.post(
        "/api/accounts/token",
        json={"username": "deleted_user", "password": "testpassword123"},
    )
    assert login_response.status_code == 200, login_response.text
    user_headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}
    await db_session.execute(
        delete(models.Account).where(models.Account.id == account["id"])
    )
    await db_session.commit()

    response = await client.get("/api/accounts/session", headers=user_headers)

    assert response.status_code == 401
    assert response.json()["detail"] == "Account no longer exists"


## Test get_single_account
# Verify admin lookup, self-lookup, cross-account privacy, and not-found/auth responses.


@pytest.mark.anyio
async def test_get_single_account_returns_account_to_admin(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # An admin can retrieve any existing account by ID.
    account = await test_account_factory("admin_lookup_user")

    response = await client.get(
        f"/api/accounts/{account['id']}", headers=admin_auth_headers
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": account["id"],
        "username": "admin_lookup_user",
        "klasse": account["klasse"],
    }


@pytest.mark.anyio
async def test_get_single_account_returns_own_account_to_user(
    client: AsyncClient,
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # A regular user can retrieve their own account details.
    account = await test_account_factory("self_lookup_user")
    login_response = await client.post(
        "/api/accounts/token",
        json={"username": "self_lookup_user", "password": "testpassword123"},
    )
    assert login_response.status_code == 200, login_response.text
    user_headers = {"Authorization": f"Bearer {login_response.json()['access_token']}"}

    response = await client.get(f"/api/accounts/{account['id']}", headers=user_headers)

    assert response.status_code == 200
    assert response.json()["id"] == account["id"]
    assert response.json()["username"] == "self_lookup_user"


@pytest.mark.anyio
async def test_get_single_account_hides_another_users_account(
    client: AsyncClient,
    test_account_factory: Callable[[str], Awaitable[dict]],
    user_auth_headers: dict[str, str],
):
    # A regular user cannot learn whether another account exists.
    other_account = await test_account_factory("other_lookup_user")

    response = await client.get(
        f"/api/accounts/{other_account['id']}", headers=user_auth_headers
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Account not found"


@pytest.mark.anyio
async def test_get_single_account_returns_not_found_for_unknown_id(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    # Even an admin receives the not-found error for an absent account ID.
    response = await client.get("/api/accounts/99999", headers=admin_auth_headers)

    assert response.status_code == 404
    assert response.json()["detail"] == "Account not found"


@pytest.mark.anyio
async def test_get_single_account_rejects_missing_token(client: AsyncClient):
    # Account details cannot be requested without a bearer token.
    response = await client.get("/api/accounts/1")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired authentication token"


## Test create_account
# Verify admin creation, case-insensitive duplicate detection, and write authorization.


@pytest.mark.anyio
async def test_create_account_stores_account_for_admin(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    # An admin can create an account and the response exposes only public fields.
    response = await client.post(
        "/api/accounts",
        json={"username": "new_account", "password": "longpassword"},
        headers=admin_auth_headers,
    )

    assert response.status_code == 201
    assert response.json()["username"] == "new_account"
    assert response.json()["klasse"]
    assert "password_hash" not in response.json()


@pytest.mark.anyio
async def test_create_account_rejects_duplicate_username(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # Usernames are unique without regard to letter case.
    await test_account_factory("existing_account")

    response = await client.post(
        "/api/accounts",
        json={"username": "EXISTING_ACCOUNT", "password": "longpassword"},
        headers=admin_auth_headers,
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "Account with this username exists already"


@pytest.mark.anyio
async def test_create_account_rejects_missing_token(client: AsyncClient):
    # Account creation requires authentication before checking admin privileges.
    response = await client.post(
        "/api/accounts",
        json={"username": "no_token_account", "password": "longpassword"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired authentication token"


@pytest.mark.anyio
async def test_create_account_rejects_regular_user(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
):
    # A logged-in regular user cannot create other accounts.
    response = await client.post(
        "/api/accounts",
        json={"username": "unauthorized_account", "password": "longpassword"},
        headers=user_auth_headers,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin privileges required"


@pytest.mark.anyio
async def test_import_accounts_csv_creates_accounts_and_returns_credentials(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    await test_account_factory("amuster")
    csv_content = (
        "Name;Vorname;G;Ausbildung;Klasse\n"
        "Muster;Anna;w;Gym-P;2gNP\n"
        "Beispiel;Bernd;m;Gym-N;3aNP\n"
        ";;;;\n"
    )

    response = await client.post(
        "/api/accounts/import-csv",
        files={"file": ("schueler.csv", csv_content, "text/csv")},
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert response.headers["content-disposition"].endswith(
        'filename="schueler-zugangsdaten.txt"'
    )
    assert response.headers["x-imported-count"] == "2"
    assert "anmuster;" in response.text
    assert "bbeispiel;" in response.text
    assert "2gNP" in response.text
    credentials = response.text.splitlines()[1:]
    german_words = {
        word.capitalize()
        for word in settings.resolve_path(settings.german_words_file)
        .read_text(encoding="utf-8-sig")
        .splitlines()
    }
    english_words = {
        word.capitalize()
        for word in account_helpers._english_words()
    }
    capitalized_words = german_words | english_words
    for line in credentials:
        _, password, _ = line.split(";")
        assert len(password) >= 20
        assert "-" in password
        password_words = password.split("-")
        assert len(password_words) >= 4
        assert all(word.capitalize() == word for word in password_words)
        assert all(word in capitalized_words for word in password_words)
        assert any(word in german_words for word in password_words)
        assert any(word in english_words for word in password_words)
    accounts_response = await client.get(
        "/api/accounts", headers=admin_auth_headers
    )
    assert len(accounts_response.json()) == 3


@pytest.mark.anyio
async def test_import_accounts_csv_rejects_regular_user(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
):
    response = await client.post(
        "/api/accounts/import-csv",
        files={"file": ("schueler.csv", "Name;Vorname;Klasse\nMuster;Anna;2A\n")},
        headers=user_auth_headers,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin privileges required"


@pytest.mark.anyio
async def test_import_accounts_csv_rejects_missing_required_columns(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    response = await client.post(
        "/api/accounts/import-csv",
        files={"file": ("schueler.csv", "Name;Vorname\nMuster;Anna\n")},
        headers=admin_auth_headers,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == (
        "Die CSV-Datei muss die Spalten Name, Vorname und Klasse enthalten."
    )
    accounts_response = await client.get(
        "/api/accounts", headers=admin_auth_headers
    )
    assert accounts_response.json() == []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("filename", "contents", "expected_status", "expected_detail"),
    [
        (
            "students.txt",
            b"Name;Vorname;Klasse\nMuster;Anna;2A\n",
            422,
            "Bitte eine CSV-Datei auswählen.",
        ),
        (
            "students.csv",
            b"\xff",
            422,
            "Die CSV-Datei muss UTF-8-kodiert sein.",
        ),
        (
            "students.csv",
            b"Name;Vorname;Klasse\nMuster;Anna\n",
            422,
            "CSV-Zeile 2: Name, Vorname und Klasse dürfen nicht leer sein.",
        ),
        (
            "students.csv",
            b"Name;Vorname;Klasse\nMuster;Anna;2A;extra\n",
            422,
            "CSV-Zeile 2: Unerwartet viele Spalten.",
        ),
        (
            "students.csv",
            b"Name;Vorname;Klasse\n;;\n",
            422,
            "Die CSV-Datei enthält keine Schülerkonten.",
        ),
    ],
)
async def test_import_accounts_csv_rejects_invalid_files_without_writes(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    filename: str,
    contents: bytes,
    expected_status: int,
    expected_detail: str,
):
    response = await client.post(
        "/api/accounts/import-csv",
        files={"file": (filename, contents, "text/csv")},
        headers=admin_auth_headers,
    )
    accounts_response = await client.get(
        "/api/accounts", headers=admin_auth_headers
    )

    assert response.status_code == expected_status
    assert response.json()["detail"] == expected_detail
    assert accounts_response.json() == []


@pytest.mark.anyio
async def test_import_accounts_csv_enforces_two_megabyte_limit(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    response = await client.post(
        "/api/accounts/import-csv",
        files={
            "file": (
                "oversized.csv",
                b"x" * 2_000_001,
                "text/csv",
            )
        },
        headers=admin_auth_headers,
    )

    assert response.status_code == 413
    assert response.json()["detail"] == "Die CSV-Datei darf höchstens 2 MB groß sein."


@pytest.mark.anyio
async def test_import_accounts_csv_uses_numeric_suffix_after_name_collisions(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    for username in ("alee", "anlee", "annlee", "annalee", "annalee2"):
        await test_account_factory(username)

    response = await client.post(
        "/api/accounts/import-csv",
        files={
            "file": (
                "students.csv",
                "Name;Vorname;Klasse\nLee;Anna;2A\nLee;Anna;2A\n",
                "text/csv",
            )
        },
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert response.headers["x-imported-count"] == "2"
    assert [line.split(";")[0] for line in response.text.splitlines()[1:]] == [
        "annalee3",
        "annalee4",
    ]


def test_generate_password_mixes_german_and_english_words(monkeypatch):
    monkeypatch.setattr(account_helpers.secrets, "choice", lambda values: values[-1])

    password = account_helpers.generate_password()

    english_words = set(
        word.capitalize() for word in account_helpers._english_words()
    )
    german_words = set(
        word.capitalize() for word in account_helpers._german_words()
    )
    password_words = password.split("-")
    assert len(password_words) >= 4
    assert len(password) >= 20
    assert all(word.capitalize() == word for word in password_words)
    assert any(word in english_words for word in password_words)
    assert any(word in german_words for word in password_words)


def test_english_wordlist_has_at_least_3000_unique_short_words():
    words = account_helpers._english_words()

    assert len(words) >= 3000
    assert len(words) == len(set(words))
    assert all(4 <= len(word) <= 10 for word in words)


## Test update_account
# Verify username/password changes, duplicate usernames, and admin-only access.


@pytest.mark.anyio
async def test_update_account_changes_username_and_password(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    account = await test_account_factory("before_update")
    response = await client.put(
        f"/api/accounts/update/{account['id']}",
        json={
            "username": "after_update",
            "password": "newpassword123",
            "klasse": "2A",
        },
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == {
        "id": account["id"],
        "username": "after_update",
        "klasse": "2A",
    }
    login_response = await client.post(
        "/api/accounts/token",
        json={"username": "after_update", "password": "newpassword123"},
    )
    assert login_response.status_code == 200


@pytest.mark.anyio
async def test_update_account_rejects_duplicate_username(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    account = await test_account_factory("account_to_rename")
    await test_account_factory("used_username")

    response = await client.put(
        f"/api/accounts/update/{account['id']}",
        json={"username": "USED_USERNAME"},
        headers=admin_auth_headers,
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Account with this username already exists"


@pytest.mark.anyio
async def test_update_account_returns_not_found_for_unknown_id(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    response = await client.put(
        "/api/accounts/update/99999",
        json={"username": "missing_account"},
        headers=admin_auth_headers,
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Account not found"


@pytest.mark.anyio
async def test_update_account_rejects_regular_user(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
):
    response = await client.put(
        "/api/accounts/update/1",
        json={"username": "unauthorized_update"},
        headers=user_auth_headers,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin privileges required"


@pytest.mark.anyio
async def test_update_account_rejects_missing_token(client: AsyncClient):
    response = await client.put(
        "/api/accounts/update/1", json={"username": "unauthorized_update"}
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired authentication token"


## Test login
# Exercise admin and user login, case-insensitive usernames, and generic credential failures.


@pytest.mark.anyio
async def test_login_returns_token_for_admin(client: AsyncClient):
    # The configured admin can log in and receives a bearer access token.
    response = await client.post(
        "/api/accounts/token",
        json={"username": "test_admin", "password": "test_password"},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    assert response.json()["access_token"]

    session_response = await client.get(
        "/api/accounts/session",
        headers={"Authorization": f"Bearer {response.json()['access_token']}"},
    )
    assert session_response.status_code == 200
    assert session_response.json() == {"valid": True, "role": "admin"}
    assert "httponly" in response.headers["set-cookie"].lower()


@pytest.mark.anyio
async def test_logout_clears_page_authentication_cookie(client: AsyncClient):
    response = await client.get("/logout", follow_redirects=False)

    assert response.status_code == 303
    assert response.headers["location"] == "/login"
    assert 'access_token=""' in response.headers["set-cookie"]


@pytest.mark.anyio
async def test_login_returns_token_for_existing_user(
    client: AsyncClient,
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # A user with the correct password receives a usable bearer token.
    await test_account_factory("login_user")

    response = await client.post(
        "/api/accounts/token",
        json={"username": "login_user", "password": "testpassword123"},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"
    session_response = await client.get(
        "/api/accounts/session",
        headers={"Authorization": f"Bearer {response.json()['access_token']}"},
    )
    assert session_response.status_code == 200
    assert session_response.json() == {"valid": True, "role": "user"}


@pytest.mark.anyio
async def test_login_is_case_insensitive_for_usernames(
    client: AsyncClient,
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # Usernames are looked up case-insensitively during login.
    await test_account_factory("CaseSensitiveUser")

    response = await client.post(
        "/api/accounts/token",
        json={"username": "casesensitiveuser", "password": "testpassword123"},
    )

    assert response.status_code == 200
    assert response.json()["token_type"] == "bearer"


@pytest.mark.anyio
async def test_login_rejects_unknown_username(client: AsyncClient):
    # An unknown username receives the generic login failure response.
    response = await client.post(
        "/api/accounts/token",
        json={"username": "unknown_user", "password": "testpassword123"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password"


@pytest.mark.anyio
async def test_login_rejects_incorrect_password(
    client: AsyncClient,
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    # An incorrect password receives the same generic failure response.
    await test_account_factory("wrong_password_user")

    response = await client.post(
        "/api/accounts/token",
        json={"username": "wrong_password_user", "password": "incorrect"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password"


@pytest.mark.anyio
async def test_login_rejects_incorrect_admin_password(client: AsyncClient):
    # The configured admin account cannot log in with an incorrect password.
    response = await client.post(
        "/api/accounts/token",
        json={"username": "test_admin", "password": "incorrect"},
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid username or password"


## Test delete_account
# Check removal, missing-account errors, and admin-only access.


@pytest.mark.anyio
async def test_delete_account_removes_account_for_admin(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    account = await test_account_factory("account_to_delete")

    response = await client.delete(
        f"/api/accounts/delete/{account['id']}", headers=admin_auth_headers
    )

    assert response.status_code == 204
    lookup_response = await client.get(
        f"/api/accounts/{account['id']}", headers=admin_auth_headers
    )
    assert lookup_response.status_code == 404
    assert lookup_response.json()["detail"] == "Account not found"


@pytest.mark.anyio
async def test_delete_account_returns_not_found_for_unknown_id(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    response = await client.delete(
        "/api/accounts/delete/99999", headers=admin_auth_headers
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Account not found"


@pytest.mark.anyio
async def test_delete_account_rejects_missing_token(client: AsyncClient):
    response = await client.delete("/api/accounts/delete/1")

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired authentication token"


@pytest.mark.anyio
async def test_delete_account_rejects_regular_user(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
):
    response = await client.delete("/api/accounts/delete/1", headers=user_auth_headers)

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin privileges required"


## Test delete accounts by Klasse
# Check bulk removal, exact class matching, counts, and admin-only access.


@pytest.mark.anyio
async def test_delete_accounts_by_klasse_removes_matching_accounts(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    test_account_factory: Callable[[str], Awaitable[dict]],
):
    first_account = await test_account_factory("bulk_delete_first")
    second_account = await test_account_factory("bulk_delete_second")
    other_account = await test_account_factory("bulk_delete_other")

    for account in (first_account, second_account):
        response = await client.put(
            f"/api/accounts/update/{account['id']}",
            json={"klasse": "2A"},
            headers=admin_auth_headers,
        )
        assert response.status_code == 200

    response = await client.put(
        f"/api/accounts/update/{other_account['id']}",
        json={"klasse": "2B"},
        headers=admin_auth_headers,
    )
    assert response.status_code == 200

    response = await client.delete(
        "/api/accounts/delete-by-klasse",
        params={"klasse": "2A"},
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == {"deleted": 2}

    accounts_response = await client.get(
        "/api/accounts", headers=admin_auth_headers
    )
    remaining = {
        account["username"]: account["klasse"]
        for account in accounts_response.json()
    }
    assert "bulk_delete_first" not in remaining
    assert "bulk_delete_second" not in remaining
    assert remaining["bulk_delete_other"] == "2B"


@pytest.mark.anyio
async def test_delete_accounts_by_klasse_returns_zero_for_no_matches(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    response = await client.delete(
        "/api/accounts/delete-by-klasse",
        params={"klasse": "unknown-class"},
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == {"deleted": 0}


@pytest.mark.anyio
async def test_delete_accounts_by_klasse_rejects_empty_klasse(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    response = await client.delete(
        "/api/accounts/delete-by-klasse",
        params={"klasse": "  "},
        headers=admin_auth_headers,
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "A class is required"


@pytest.mark.anyio
async def test_delete_accounts_by_klasse_rejects_missing_token(
    client: AsyncClient,
):
    response = await client.delete(
        "/api/accounts/delete-by-klasse",
        params={"klasse": "2A"},
    )

    assert response.status_code == 401


@pytest.mark.anyio
async def test_delete_accounts_by_klasse_rejects_regular_user(
    client: AsyncClient,
    user_auth_headers: dict[str, str],
):
    response = await client.delete(
        "/api/accounts/delete-by-klasse",
        params={"klasse": "2A"},
        headers=user_auth_headers,
    )

    assert response.status_code == 403
    assert response.json()["detail"] == "Admin privileges required"
