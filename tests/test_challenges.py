from datetime import UTC, datetime, timedelta
from pathlib import Path
import re

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import challenge_pages
import models
from answer_validation import answers_match
from randomized_challenges import (
    GERMAN_4_LETTER_WORDS,
    GERMAN_8_LETTER_WORDS,
    decrypt_cipher_text,
    encrypt_cipher_text,
    generate_practice_challenge,
    generate_randomized_challenge,
)


def test_caesar_reported_example_round_trips():
    ciphertext = encrypt_cipher_text("MEHAIXEF", 16)
    assert ciphertext == "CUXQYNUV"
    assert decrypt_cipher_text(ciphertext, 16) == "MEHAIXEF"


def test_reported_caesar_decryption_challenge_uses_original_word_as_answer():
    plaintext = decrypt_cipher_text("YLZGCRCP", 24)
    assert plaintext == "ANBIETER"
    assert plaintext in GERMAN_8_LETTER_WORDS
    assert encrypt_cipher_text(plaintext, 24) == "YLZGCRCP"
    assert answers_match([plaintext], [plaintext])
    assert not answers_match([plaintext], ["WJXEAPAN"])


def test_vigenere_word_list_example_round_trips():
    plaintext = "ABFLUGZE"
    key = "TEST"
    ciphertext = encrypt_cipher_text(plaintext, key)
    assert decrypt_cipher_text(ciphertext, key) == plaintext


async def add_challenge(
    db_session: AsyncSession,
    title: str,
    html_filename: str,
    position: int,
    active: bool = True,
) -> models.Challenge:
    challenge = models.Challenge(
        title=title,
        html_filename=html_filename,
        position=position,
        active=active,
    )
    db_session.add(challenge)
    await db_session.commit()
    return challenge


@pytest.mark.parametrize(
    "filename, cipher, operation",
    [
        ("caesar_encrypt.html", "Caesar", "encrypt"),
        ("caesar_decrypt.html", "Caesar", "decrypt"),
        ("vigenere_encrypt.html", "Vigenère", "encrypt"),
        ("vigenere_decrypt.html", "Vigenère", "decrypt"),
    ],
)
def test_randomized_challenge_is_stable_and_uses_word_list(
    filename: str,
    cipher: str,
    operation: str,
):
    started_at = datetime(2026, 11, 13, 7, tzinfo=UTC)
    challenge = generate_randomized_challenge(filename, 12, started_at)
    resumed_challenge = generate_randomized_challenge(filename, 12, started_at)
    next_run = generate_randomized_challenge(
        filename,
        12,
        started_at + timedelta(seconds=1),
    )

    assert challenge == resumed_challenge
    assert challenge.prompt["cipher"] == cipher
    assert challenge.prompt["operation"] == operation
    assert len(challenge.prompt["text"]) == 8
    assert len(challenge.expected_answers[0]) == 8
    plaintext = (
        challenge.prompt["text"]
        if operation == "encrypt"
        else challenge.expected_answers[0]
    )
    assert plaintext in GERMAN_8_LETTER_WORDS
    key = challenge.prompt["key"]
    shifts = (
        [key] * len(plaintext)
        if isinstance(key, int)
        else [
            ord(key[index % len(key)]) - ord("A")
            for index in range(len(plaintext))
        ]
    )
    expected_ciphertext = "".join(
        chr((ord(letter) - ord("A") + shift) % 26 + ord("A"))
        for letter, shift in zip(plaintext, shifts)
    )
    if operation == "encrypt":
        assert plaintext == challenge.prompt["text"]
        assert challenge.expected_answers == [expected_ciphertext]
        assert encrypt_cipher_text(plaintext, key) == challenge.expected_answers[0]
    else:
        assert plaintext == challenge.expected_answers[0]
        assert challenge.prompt["text"] == expected_ciphertext
        assert decrypt_cipher_text(challenge.prompt["text"], key) == plaintext
    assert challenge != next_run
    if cipher == "Caesar":
        assert isinstance(challenge.prompt["key"], int)
        assert 1 <= challenge.prompt["key"] <= 25
    else:
        assert isinstance(challenge.prompt["key"], str)
        assert len(challenge.prompt["key"]) == 4
        assert challenge.prompt["key"] in GERMAN_4_LETTER_WORDS


@pytest.mark.parametrize(
    "filename, operation",
    [
        ("rsa_key_generation.html", "key_generation"),
        ("rsa_encrypt.html", "encrypt"),
        ("rsa_decrypt.html", "decrypt"),
    ],
)
def test_rsa_challenges_are_stable_and_mathematically_consistent(
    filename: str,
    operation: str,
):
    started_at = datetime(2026, 11, 13, 7, tzinfo=UTC)
    challenge = generate_randomized_challenge(filename, 12, started_at)
    assert challenge == generate_randomized_challenge(filename, 12, started_at)
    assert challenge != generate_randomized_challenge(
        filename,
        12,
        started_at + timedelta(seconds=1),
    )

    prompt = challenge.prompt
    if operation == "key_generation":
        p, q = prompt["p"], prompt["q"]
        modulus, phi = challenge.expected_answers
        assert modulus == p * q
        assert phi == (p - 1) * (q - 1)
    elif operation == "encrypt":
        assert challenge.expected_answers == [
            pow(prompt["message"], prompt["e"], prompt["n"])
        ]
    else:
        message = pow(prompt["ciphertext"], prompt["d"], prompt["n"])
        assert challenge.expected_answers == [message]


async def get_test_account(
    db_session: AsyncSession,
    username: str = "test_user",
) -> models.Account:
    result = await db_session.execute(
        select(models.Account).where(models.Account.username == username)
    )
    account = result.scalar_one()
    await db_session.refresh(account)
    return account


@pytest.mark.anyio
async def test_challenge_admin_api_exposes_no_answer_keys(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    user_auth_headers: dict[str, str],
    db_session: AsyncSession,
):
    challenge = await add_challenge(
        db_session,
        "Caesar encryption",
        "caesar_encrypt.html",
        0,
    )

    admin_response = await client.get(
        "/api/challenges",
        headers=admin_auth_headers,
    )
    learner_response = await client.get(
        "/api/challenges",
        headers=user_auth_headers,
    )

    assert admin_response.status_code == 200
    assert "solution" not in admin_response.json()[0]
    assert learner_response.status_code == 403
    assert challenge.title == "Caesar encryption"


@pytest.mark.anyio
async def test_get_challenge_returns_one_definition_only_to_admin(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    user_auth_headers: dict[str, str],
    db_session: AsyncSession,
):
    challenge = await add_challenge(
        db_session, "Editable challenge", "caesar_encrypt.html", 0
    )

    response = await client.get(
        f"/api/challenges/{challenge.id}", headers=admin_auth_headers
    )
    missing_response = await client.get(
        "/api/challenges/99999", headers=admin_auth_headers
    )
    learner_response = await client.get(
        f"/api/challenges/{challenge.id}", headers=user_auth_headers
    )
    unauthenticated_response = await client.get(f"/api/challenges/{challenge.id}")

    assert response.status_code == 200
    assert response.json() == {
        "id": challenge.id,
        "title": "Editable challenge",
        "html_filename": "caesar_encrypt.html",
        "position": 0,
        "active": True,
    }
    assert missing_response.status_code == 404
    assert missing_response.json()["detail"] == "Challenge not found"
    assert learner_response.status_code == 403
    assert unauthenticated_response.status_code == 401


@pytest.mark.anyio
async def test_admin_can_reset_all_challenge_leaderboard_times(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
):
    accounts = [
        models.Account(
            username="reset_all_first",
            password_hash="test-hash",
            klasse="7A",
            record_time=12_000,
            previous_record_time=14_000,
        ),
        models.Account(
            username="reset_all_second",
            password_hash="test-hash",
            klasse="7B",
            record_time=16_000,
        ),
        models.Account(
            username="reset_all_without_time",
            password_hash="test-hash",
            klasse="7A",
        ),
    ]
    db_session.add_all(accounts)
    await db_session.commit()

    response = await client.post(
        "/api/challenges/leaderboard/reset",
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == {"reset": 2}
    for account in accounts:
        await db_session.refresh(account)
        assert account.record_time is None
    assert accounts[0].previous_record_time == 14_000


@pytest.mark.anyio
async def test_admin_can_reset_only_one_klasse_leaderboard_times(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
):
    selected = models.Account(
        username="reset_selected",
        password_hash="test-hash",
        klasse="7A",
        record_time=12_000,
    )
    other_class = models.Account(
        username="reset_other_class",
        password_hash="test-hash",
        klasse="7B",
        record_time=16_000,
    )
    no_record = models.Account(
        username="reset_selected_no_record",
        password_hash="test-hash",
        klasse="7A",
    )
    db_session.add_all([selected, other_class, no_record])
    await db_session.commit()

    response = await client.post(
        "/api/challenges/leaderboard/reset",
        params={"klasse": " 7A "},
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert response.json() == {"reset": 1}
    await db_session.refresh(selected)
    await db_session.refresh(other_class)
    await db_session.refresh(no_record)
    assert selected.record_time is None
    assert other_class.record_time == 16_000
    assert no_record.record_time is None


@pytest.mark.anyio
async def test_challenge_leaderboard_reset_requires_admin_and_valid_class(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    user_auth_headers: dict[str, str],
):
    unauthenticated = await client.post("/api/challenges/leaderboard/reset")
    learner = await client.post(
        "/api/challenges/leaderboard/reset",
        headers=user_auth_headers,
    )
    invalid_class = await client.post(
        "/api/challenges/leaderboard/reset",
        params={"klasse": "not-registered"},
        headers=admin_auth_headers,
    )
    blank_class = await client.post(
        "/api/challenges/leaderboard/reset",
        params={"klasse": "  "},
        headers=admin_auth_headers,
    )

    assert unauthenticated.status_code == 401
    assert learner.status_code == 403
    assert invalid_class.status_code == 400
    assert invalid_class.json()["detail"] == "Invalid leaderboard class"
    assert blank_class.status_code == 422
    assert blank_class.json()["detail"] == "A class is required"


@pytest.mark.anyio
async def test_admin_page_includes_class_scoped_leaderboard_reset_control(
    client: AsyncClient,
):
    response = await client.get("/account")

    assert response.status_code == 200
    assert 'id="resetChallengeLeaderboardForm"' in response.text
    assert 'id="resetLeaderboardKlasse"' in response.text
    assert "Alle Klassen" in response.text
    assert "Bestzeiten zurücksetzen" in response.text


@pytest.mark.anyio
async def test_admin_can_delete_challenge_and_clear_run_state(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
    test_account_factory,
):
    await test_account_factory("challenge_delete_user")
    challenge = await add_challenge(
        db_session, "Removed challenge", "caesar_encrypt.html", 0
    )
    account = await get_test_account(db_session, "challenge_delete_user")
    account.record_time = 18_000
    account.start_time = datetime.now(UTC)
    account.end_time = datetime.now(UTC)
    account.previous_record_time = 21_000
    account.current_challenge_id = challenge.id
    account.current_challenge_complete = True
    await db_session.commit()

    response = await client.delete(
        f"/api/challenges/delete/{challenge.id}", headers=admin_auth_headers
    )

    assert response.status_code == 204
    assert await db_session.get(models.Challenge, challenge.id) is None
    await db_session.refresh(account)
    assert account.start_time is None
    assert account.end_time is None
    assert account.previous_record_time is None
    assert account.current_challenge_id is None
    assert account.current_challenge_complete is False
    assert account.record_time == 18_000

    missing_response = await client.delete(
        "/api/challenges/delete/99999", headers=admin_auth_headers
    )
    assert missing_response.status_code == 404
    assert missing_response.json()["detail"] == "Challenge not found"


@pytest.mark.anyio
async def test_abandon_challenge_run_clears_only_an_active_user_run(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    challenge = await add_challenge(
        db_session, "Abandoned challenge", "caesar_encrypt.html", 0
    )
    account = await get_test_account(db_session)
    account.record_time = 15_000
    account.start_time = datetime.now(UTC)
    account.previous_record_time = 17_000
    account.current_challenge_id = challenge.id
    account.current_challenge_complete = True
    await db_session.commit()

    response = await client.post(
        "/api/challenges/run/abandon", headers=user_auth_headers
    )

    assert response.status_code == 204
    await db_session.refresh(account)
    assert account.start_time is None
    assert account.end_time is None
    assert account.previous_record_time is None
    assert account.current_challenge_id is None
    assert account.current_challenge_complete is False
    assert account.record_time == 15_000

    repeated_response = await client.post(
        "/api/challenges/run/abandon", headers=user_auth_headers
    )
    assert repeated_response.status_code == 204


@pytest.mark.anyio
async def test_randomized_cipher_challenges_keep_answers_server_side_and_validate(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    filenames = [
        "caesar_encrypt.html",
        "caesar_decrypt.html",
        "vigenere_encrypt.html",
        "vigenere_decrypt.html",
    ]
    challenges = [
        await add_challenge(db_session, filename, filename, index)
        for index, filename in enumerate(filenames)
    ]
    account = await get_test_account(db_session)
    account.start_time = datetime.now(UTC)

    for index, challenge in enumerate(challenges):
        account.current_challenge_id = challenge.id
        account.current_challenge_complete = False
        await db_session.commit()
        await db_session.refresh(account)

        randomized = generate_randomized_challenge(
            challenge.html_filename,
            account.id,
            account.start_time,
        )
        page_response = await client.get(
            f"/challenge/{challenge.id}",
            headers=user_auth_headers,
        )
        assert page_response.status_code == 200
        assert randomized.prompt["text"] in page_response.text
        assert randomized.expected_answers[0] not in page_response.text
        challenge_content = await client.get(
            f"/challenge-content/{challenge.id}/{challenge.html_filename}",
            headers=user_auth_headers,
        )
        assert challenge_content.status_code == 200
        assert "exercise-theme.js" in challenge_content.text
        assert "challenge-alphabet-section" in challenge_content.text
        assert 'id="caesarShift"' in challenge_content.text
        assert "challenge-vigenere-key" not in challenge_content.text
        assert "challenge-alphabet-help" not in challenge_content.text

        if index == 0:
            incorrect_response = await client.post(
                f"/api/challenges/{challenge.id}/check",
                headers=user_auth_headers,
                json={"answers": ["not the answer"]},
            )
            assert incorrect_response.status_code == 400

        correct_response = await client.post(
            f"/api/challenges/{challenge.id}/check",
            headers=user_auth_headers,
            json={"answers": randomized.expected_answers},
        )
        assert correct_response.status_code == 200
        assert correct_response.json()["completed"] is True


@pytest.mark.anyio
async def test_admin_can_create_update_and_order_randomized_challenges(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    first_response = await client.post(
        "/api/challenges",
        headers=admin_auth_headers,
        json={
            "title": "First",
            "html_filename": "caesar_encrypt.html",
        },
    )
    second_response = await client.post(
        "/api/challenges",
        headers=admin_auth_headers,
        json={
            "title": "Second",
            "html_filename": "caesar_decrypt.html",
        },
    )
    assert first_response.status_code == 201
    assert second_response.status_code == 201

    first_id = first_response.json()["id"]
    second_id = second_response.json()["id"]
    update_response = await client.put(
        f"/api/challenges/update/{first_id}",
        headers=admin_auth_headers,
        json={"title": "Updated first"},
    )
    order_response = await client.put(
        "/api/challenges/order",
        headers=admin_auth_headers,
        json={"challenge_ids": [second_id, first_id]},
    )

    assert update_response.status_code == 200
    assert update_response.json()["title"] == "Updated first"
    assert "solution" not in update_response.json()
    assert order_response.status_code == 200
    assert first_response.json()["active"] is False
    assert [item["id"] for item in order_response.json()] == [second_id, first_id]


@pytest.mark.anyio
async def test_challenge_create_and_update_reject_case_insensitive_duplicates(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    db_session: AsyncSession,
):
    first = await add_challenge(
        db_session, "Existing title", "caesar_encrypt.html", 0
    )
    second = await add_challenge(
        db_session, "Second title", "caesar_decrypt.html", 1
    )

    duplicate_title = await client.post(
        "/api/challenges",
        headers=admin_auth_headers,
        json={"title": "EXISTING TITLE", "html_filename": "rsa_encrypt.html"},
    )
    duplicate_filename = await client.post(
        "/api/challenges",
        headers=admin_auth_headers,
        json={"title": "Third title", "html_filename": "caesar_decrypt.html"},
    )
    update_title = await client.put(
        f"/api/challenges/update/{second.id}",
        headers=admin_auth_headers,
        json={"title": "existing title"},
    )
    update_filename = await client.put(
        f"/api/challenges/update/{second.id}",
        headers=admin_auth_headers,
        json={"html_filename": first.html_filename},
    )
    update_unregistered = await client.put(
        f"/api/challenges/update/{second.id}",
        headers=admin_auth_headers,
        json={"html_filename": "static.html"},
    )
    missing_update = await client.put(
        "/api/challenges/update/99999",
        headers=admin_auth_headers,
        json={"title": "Missing challenge"},
    )

    assert duplicate_title.status_code == 409
    assert duplicate_title.json()["detail"] == "Challenge with this title already exists"
    assert duplicate_filename.status_code == 409
    assert duplicate_filename.json()["detail"] == (
        "Challenge with this filename already exists"
    )
    assert update_title.status_code == 409
    assert update_title.json()["detail"] == "Challenge with this title already exists"
    assert update_filename.status_code == 409
    assert update_filename.json()["detail"] == (
        "Challenge with this filename already exists"
    )
    assert update_unregistered.status_code == 422
    assert update_unregistered.json()["detail"] == (
        "Challenge file has no registered randomizer"
    )
    assert missing_update.status_code == 404
    assert missing_update.json()["detail"] == "Challenge not found"


@pytest.mark.anyio
async def test_challenge_order_requires_each_definition_exactly_once(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
):
    first = await add_challenge(
        db_session, "Order first", "caesar_encrypt.html", 0
    )
    second = await add_challenge(
        db_session, "Order second", "caesar_decrypt.html", 1, active=False
    )

    incomplete = await client.put(
        "/api/challenges/order",
        headers=admin_auth_headers,
        json={"challenge_ids": [first.id]},
    )
    duplicate = await client.put(
        "/api/challenges/order",
        headers=admin_auth_headers,
        json={"challenge_ids": [first.id, first.id]},
    )
    unknown = await client.put(
        "/api/challenges/order",
        headers=admin_auth_headers,
        json={"challenge_ids": [first.id, 99999]},
    )
    valid = await client.put(
        "/api/challenges/order",
        headers=admin_auth_headers,
        json={"challenge_ids": [second.id, first.id]},
    )

    for response in (incomplete, duplicate, unknown):
        assert response.status_code == 400
        assert response.json()["detail"] == "Include each challenge exactly once"
    assert valid.status_code == 200
    ordered = {item["id"]: item for item in valid.json()}
    assert [item["id"] for item in valid.json()] == [second.id, first.id]
    assert ordered[second.id]["position"] == -1
    assert ordered[first.id]["position"] == 0


@pytest.mark.anyio
async def test_challenge_activation_rejects_duplicate_positions_and_incomplete_ids(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
):
    first = await add_challenge(
        db_session, "Activation first", "caesar_encrypt.html", 0
    )
    second = await add_challenge(
        db_session, "Activation second", "caesar_decrypt.html", 1
    )

    duplicate_position = await client.put(
        "/api/challenges/activation/change",
        headers=admin_auth_headers,
        json={
            "challenges": [
                {"challenge_id": first.id, "position": 0, "active": True},
                {"challenge_id": second.id, "position": 0, "active": True},
            ]
        },
    )
    incomplete = await client.put(
        "/api/challenges/activation/change",
        headers=admin_auth_headers,
        json={
            "challenges": [
                {"challenge_id": first.id, "position": 0, "active": True}
            ]
        },
    )

    assert duplicate_position.status_code == 400
    assert duplicate_position.json()["detail"] == (
        "Assigned challenge positions must be unique"
    )
    assert incomplete.status_code == 400
    assert incomplete.json()["detail"] == (
        "Include each existing challenge exactly once"
    )


@pytest.mark.anyio
async def test_user_challenge_check_requires_current_active_run(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    current = await add_challenge(
        db_session, "Current check", "caesar_encrypt.html", 0
    )
    next_challenge = await add_challenge(
        db_session, "Next check", "caesar_decrypt.html", 1
    )
    inactive = await add_challenge(
        db_session,
        "Inactive check",
        "vigenere_encrypt.html",
        2,
        active=False,
    )
    account = await get_test_account(db_session)

    no_run_response = await client.post(
        f"/api/challenges/{current.id}/check",
        headers=user_auth_headers,
        json={"answers": ["anything"]},
    )

    account.start_time = datetime.now(UTC)
    account.current_challenge_id = current.id
    await db_session.commit()
    wrong_current_response = await client.post(
        f"/api/challenges/{next_challenge.id}/check",
        headers=user_auth_headers,
        json={"answers": ["anything"]},
    )

    account.current_challenge_id = inactive.id
    await db_session.commit()
    inactive_response = await client.post(
        f"/api/challenges/{inactive.id}/check",
        headers=user_auth_headers,
        json={"answers": ["anything"]},
    )

    assert no_run_response.status_code == 409
    assert no_run_response.json()["detail"] == "No active challenge run"
    assert wrong_current_response.status_code == 409
    assert wrong_current_response.json()["detail"] == "Challenge is not current"
    assert inactive_response.status_code == 404
    assert inactive_response.json()["detail"] == "Challenge not found"
    await db_session.refresh(account)
    assert account.start_time is None
    assert account.current_challenge_id is None
    assert account.current_challenge_complete is False


@pytest.mark.anyio
async def test_admin_can_activate_and_deactivate_challenges(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
):
    first = await add_challenge(
        db_session,
        "First",
        "caesar_encrypt.html",
        0,
    )
    second = await add_challenge(
        db_session,
        "Second",
        "caesar_decrypt.html",
        1,
    )

    response = await client.put(
        "/api/challenges/activation/change",
        headers=admin_auth_headers,
        json={
            "challenges": [
                {"challenge_id": first.id, "position": -1, "active": False},
                {"challenge_id": second.id, "position": 0, "active": True},
            ]
        },
    )

    assert response.status_code == 200, response.text
    challenges_by_id = {item["id"]: item for item in response.json()}
    assert challenges_by_id[first.id]["active"] is False
    assert challenges_by_id[first.id]["position"] == -1
    assert challenges_by_id[second.id]["active"] is True
    assert challenges_by_id[second.id]["position"] == 0


@pytest.mark.anyio
async def test_admin_can_create_only_registered_randomized_challenges(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
):
    response = await client.post(
        "/api/challenges",
        headers=admin_auth_headers,
        json={
            "title": "Randomized Caesar",
            "html_filename": "caesar_encrypt.html",
        },
    )

    assert response.status_code == 201
    assert "solution" not in response.json()

    unregistered_response = await client.post(
        "/api/challenges",
        headers=admin_auth_headers,
        json={"title": "Unregistered challenge", "html_filename": "static.html"},
    )
    assert unregistered_response.status_code == 422


@pytest.mark.anyio
async def test_learner_challenge_run_uses_only_active_challenges(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    active = await add_challenge(
        db_session,
        "Active challenge",
        "caesar_encrypt.html",
        0,
    )
    await add_challenge(
        db_session,
        "Inactive challenge",
        "caesar_decrypt.html",
        1,
        active=False,
    )

    intro_response = await client.get("/challenge", headers=user_auth_headers)
    start_response = await client.post(
        "/challenge/start",
        headers=user_auth_headers,
        follow_redirects=False,
    )
    account = await get_test_account(db_session)
    assert account.start_time is not None
    answer = generate_randomized_challenge(
        active.html_filename,
        account.id,
        account.start_time,
    ).expected_answers
    check_response = await client.post(
        f"/api/challenges/{active.id}/check",
        headers=user_auth_headers,
        json={"answers": answer},
    )

    assert intro_response.status_code == 200
    assert "Löse 1 Challenges" in intro_response.text
    assert start_response.headers["location"].endswith(f"/challenge/{active.id}")
    assert check_response.status_code == 200
    assert check_response.json() == {"completed": True, "is_last": True}


@pytest.mark.anyio
async def test_admin_can_practice_challenges_without_saved_time_or_completion(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
):
    first = await add_challenge(
        db_session,
        "Practice first",
        "caesar_encrypt.html",
        0,
    )
    last = await add_challenge(
        db_session,
        "Practice last",
        "vigenere_decrypt.html",
        1,
    )

    home_response = await client.get("/", headers=admin_auth_headers)
    intro_response = await client.get("/challenge", headers=admin_auth_headers)
    start_response = await client.post(
        "/challenge/start",
        headers=admin_auth_headers,
        follow_redirects=False,
    )
    first_page = await client.get(
        f"/challenge/{first.id}",
        headers=admin_auth_headers,
    )
    content_response = await client.get(
        f"/challenge-content/{first.id}/{first.html_filename}",
        headers=admin_auth_headers,
    )
    next_response = await client.post(
        f"/challenge/{first.id}/next",
        headers=admin_auth_headers,
        follow_redirects=False,
    )
    randomized = generate_practice_challenge(last.html_filename)
    answer_response = await client.post(
        f"/api/challenges/{last.id}/check",
        headers=admin_auth_headers,
        json={"answers": randomized.expected_answers},
    )
    finish_response = await client.post(
        f"/challenge/{last.id}/finish",
        headers=admin_auth_headers,
        follow_redirects=False,
    )

    assert "Herausforderungen" in home_response.text
    assert "ohne Zeitmessung" in home_response.text
    assert "Deine Zeit und dein Fortschritt werden nicht gespeichert" in intro_response.text
    assert start_response.status_code == 303
    assert start_response.headers["location"].endswith(f"/challenge/{first.id}")
    assert first_page.status_code == 200
    assert 'data-admin-practice="true"' in first_page.text
    assert content_response.status_code == 200
    assert next_response.status_code == 303
    assert next_response.headers["location"].endswith(f"/challenge/{last.id}")
    assert answer_response.status_code == 200
    assert answer_response.json() == {"completed": True, "is_last": True}
    assert finish_response.status_code == 303
    assert finish_response.headers["location"].endswith("/challenge/victory")

    account_result = await db_session.execute(select(models.Account))
    assert account_result.scalars().all() == []
    assert first.position == 0

    db_session.add_all(
        [
            models.Account(
                username="Fastest",
                password_hash="test-hash",
                record_time=9_000,
            ),
            models.Account(
                username="Second fastest",
                password_hash="test-hash",
                record_time=12_000,
            ),
        ]
    )
    await db_session.commit()
    victory_response = await client.get(
        "/challenge/victory",
        headers=admin_auth_headers,
    )

    assert victory_response.status_code == 200
    assert "Deine Zeit wird nicht gespeichert" in victory_response.text
    assert "Fastest" in victory_response.text
    assert "Second fastest" in victory_response.text
    assert "00:09.000" in victory_response.text


@pytest.mark.anyio
async def test_challenge_run_requires_correct_answers_and_saves_new_record(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    # The current-step pointer enforces ordering and survives a page refresh.
    first = await add_challenge(
        db_session,
        "First challenge",
        "caesar_encrypt.html",
        0,
    )
    last = await add_challenge(
        db_session,
        "Last challenge",
        "vigenere_decrypt.html",
        1,
    )
    account = await get_test_account(db_session)
    account.record_time = 60_000
    await db_session.commit()

    start_response = await client.post(
        "/challenge/start",
        headers=user_auth_headers,
        follow_redirects=False,
    )
    assert start_response.status_code == 303
    assert start_response.headers["location"].endswith(f"/challenge/{first.id}")
    await db_session.refresh(account)
    assert account.start_time is not None
    assert account.end_time is None
    assert account.current_challenge_id == first.id
    first_answer_value = generate_randomized_challenge(
        first.html_filename,
        account.id,
        account.start_time,
    ).expected_answers

    resume_response = await client.get(
        "/challenge",
        headers=user_auth_headers,
        follow_redirects=False,
    )
    player_response = await client.get(
        f"/challenge/{first.id}",
        headers=user_auth_headers,
    )
    assert resume_response.status_code == 303
    assert resume_response.headers["location"].endswith(f"/challenge/{first.id}")
    assert player_response.status_code == 200
    assert "First challenge" in player_response.text
    assert "correct" not in player_response.text

    ahead_response = await client.get(
        f"/challenge/{last.id}",
        headers=user_auth_headers,
        follow_redirects=False,
    )
    assert ahead_response.status_code == 303
    assert ahead_response.headers["location"].endswith(f"/challenge/{first.id}")

    wrong_answer = await client.post(
        f"/api/challenges/{first.id}/check",
        headers=user_auth_headers,
        json={"answers": ["wrong"]},
    )
    assert wrong_answer.status_code == 400
    assert wrong_answer.json()["detail"] == "Challenge answers are incorrect"

    first_answer = await client.post(
        f"/api/challenges/{first.id}/check",
        headers=user_auth_headers,
        json={"answers": first_answer_value},
    )
    assert first_answer.status_code == 200
    assert first_answer.json() == {"completed": True, "is_last": False}

    next_response = await client.post(
        f"/challenge/{first.id}/next",
        headers=user_auth_headers,
        follow_redirects=False,
    )
    assert next_response.status_code == 303
    assert next_response.headers["location"].endswith(f"/challenge/{last.id}")

    await db_session.refresh(account)
    last_answer_value = generate_randomized_challenge(
        last.html_filename,
        account.id,
        account.start_time,
    ).expected_answers
    last_answer = await client.post(
        f"/api/challenges/{last.id}/check",
        headers=user_auth_headers,
        json={"answers": last_answer_value},
    )
    assert last_answer.status_code == 200
    assert last_answer.json() == {"completed": True, "is_last": True}

    account.start_time = datetime.now(UTC) - timedelta(seconds=20)
    await db_session.commit()
    finish_response = await client.post(
        f"/challenge/{last.id}/finish",
        headers=user_auth_headers,
        follow_redirects=False,
    )
    assert finish_response.status_code == 303
    assert finish_response.headers["location"].endswith("/challenge/victory")

    await db_session.refresh(account)
    assert account.end_time is not None
    assert account.record_time is not None and account.record_time < 60_000
    assert account.previous_record_time == 60_000
    victory_response = await client.get(
        "/challenge/victory",
        headers=user_auth_headers,
    )
    assert victory_response.status_code == 200
    assert "Neuer Rekord" in victory_response.text
    assert "01:00.000" in victory_response.text


@pytest.mark.anyio
async def test_leaving_for_another_page_abandons_an_active_run(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    challenge = await add_challenge(
        db_session,
        "Active challenge",
        "caesar_decrypt.html",
        0,
    )
    account = await get_test_account(db_session)
    account.start_time = datetime.now(UTC)
    account.current_challenge_id = challenge.id
    await db_session.commit()

    response = await client.get("/chapters", headers=user_auth_headers)

    assert response.status_code == 200
    await db_session.refresh(account)
    assert account.start_time is None
    assert account.current_challenge_id is None
    assert account.current_challenge_complete is False


@pytest.mark.anyio
async def test_give_up_returns_to_intro_and_preserves_best_record(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    challenge = await add_challenge(
        db_session,
        "Give-up challenge",
        "vigenere_encrypt.html",
        0,
    )
    account = await get_test_account(db_session)
    account.record_time = 12_345
    await db_session.commit()

    intro_response = await client.get("/challenge", headers=user_auth_headers)
    start_response = await client.post(
        "/challenge/start",
        headers=user_auth_headers,
        follow_redirects=False,
    )
    abandon_response = await client.post(
        "/challenge/abandon",
        headers=user_auth_headers,
        follow_redirects=False,
    )

    assert intro_response.status_code == 200
    assert "Dein bisheriger Rekord" in intro_response.text
    assert start_response.status_code == 303
    assert abandon_response.status_code == 303
    assert abandon_response.headers["location"].endswith("/challenge")
    await db_session.refresh(account)
    assert account.start_time is None
    assert account.end_time is None
    assert account.current_challenge_id is None
    assert account.record_time == 12_345
    assert challenge.position == 0


@pytest.mark.anyio
async def test_victory_leaderboard_shows_top_ten_and_current_neighbors(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    account = await get_test_account(db_session)
    account.record_time = 14_000
    account.start_time = datetime.now(UTC) - timedelta(seconds=14)
    account.end_time = datetime.now(UTC)
    db_session.add_all(
        [
            models.Account(
                username=f"rank_{rank}",
                password_hash="test-hash",
                record_time=rank * 1_000,
            )
            for rank in list(range(1, 14)) + [15, 16]
        ]
    )
    await db_session.commit()

    response = await client.get("/challenge/victory", headers=user_auth_headers)

    assert response.status_code == 200
    assert [
        int(rank)
        for rank in re.findall(r'data-rank="(\d+)"', response.text)
    ] == list(range(1, 11)) + [13, 14, 15]
    assert "rank_13" in response.text
    assert "test_user" in response.text
    assert "rank_15" in response.text
    assert "rank_11" not in response.text
    assert "rank_12" not in response.text


@pytest.mark.anyio
async def test_challenge_leaderboard_can_switch_between_all_and_current_klasse(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    account = await get_test_account(db_session)
    account.klasse = "7A"
    account.record_time = 9_000
    account.start_time = datetime.now(UTC) - timedelta(seconds=9)
    account.end_time = datetime.now(UTC)
    db_session.add_all(
        [
            models.Account(
                username="classmate",
                password_hash="test-hash",
                klasse="7A",
                record_time=8_000,
            ),
            models.Account(
                username="other_class",
                password_hash="test-hash",
                klasse="7B",
                record_time=1_000,
            ),
        ]
    )
    await db_session.commit()

    class_response = await client.get(
        "/challenge/victory?klasse=7A",
        headers=user_auth_headers,
    )
    all_response = await client.get(
        "/challenge/victory",
        headers=user_auth_headers,
    )
    other_class_response = await client.get(
        "/challenge/victory?klasse=7B",
        headers=user_auth_headers,
    )

    assert class_response.status_code == 200
    assert "classmate" in class_response.text
    assert "test_user" in class_response.text
    assert "other_class" not in class_response.text
    assert [
        int(rank)
        for rank in re.findall(r'data-rank="(\d+)"', class_response.text)
    ] == [1, 2]
    assert all_response.status_code == 200
    assert "other_class" in all_response.text
    assert other_class_response.status_code == 403


@pytest.mark.anyio
async def test_admin_can_filter_challenge_leaderboard_by_registered_klasse(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
):
    db_session.add_all(
        [
            models.Account(
                username="class_7a",
                password_hash="test-hash",
                klasse="7A",
                record_time=8_000,
            ),
            models.Account(
                username="class_7b",
                password_hash="test-hash",
                klasse="7B",
                record_time=7_000,
            ),
        ]
    )
    await db_session.commit()

    response = await client.get(
        "/challenge/victory?klasse=7B",
        headers=admin_auth_headers,
    )

    assert response.status_code == 200
    assert "class_7b" in response.text
    assert "class_7a" not in response.text
    assert 'value="7A"' in response.text
    assert 'value="7B" selected' in response.text


@pytest.mark.anyio
async def test_challenge_content_serves_only_current_challenge_file(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch,
    tmp_path: Path,
    user_auth_headers: dict[str, str],
):
    # The HTML entrypoint is allowed, but another HTML file cannot be substituted.
    challenge = await add_challenge(
        db_session,
        "File challenge",
        "caesar_encrypt.html",
        0,
    )
    challenge_file = tmp_path / "caesar_encrypt.html"
    challenge_file.write_text("<h1>Challenge body</h1>", encoding="utf-8")
    monkeypatch.setattr(challenge_pages, "CHALLENGES_DIRECTORY", tmp_path)

    account = await get_test_account(db_session)
    account.start_time = datetime.now(UTC)
    account.current_challenge_id = challenge.id
    await db_session.commit()

    response = await client.get(
        f"/challenge-content/{challenge.id}/caesar_encrypt.html",
        headers=user_auth_headers,
    )
    other_file = await client.get(
        f"/challenge-content/{challenge.id}/other.html",
        headers=user_auth_headers,
    )

    assert response.status_code == 200
    assert response.text == "<h1>Challenge body</h1>"
    assert other_file.status_code == 404
