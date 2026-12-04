import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import main
import models
import seed_database


async def add_chapter(db_session: AsyncSession) -> models.Chapter:
    chapter = models.Chapter(title="Progress chapter", position=0, active=True)
    db_session.add(chapter)
    await db_session.flush()
    return chapter


async def add_exercise(
    db_session: AsyncSession,
    chapter_id: int,
    title: str,
    position: int,
    *,
    requires_previous: bool = False,
) -> models.Exercise:
    exercise = models.Exercise(
        title=title,
        html_filename=f"{title.lower().replace(' ', '-')}.html",
        requires_previous=requires_previous,
        chapter_id=chapter_id,
        position=position,
    )
    db_session.add(exercise)
    await db_session.flush()
    return exercise


@pytest.mark.anyio
async def test_locked_exercise_blocks_later_exercises_until_previous_is_completed(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
    tmp_path,
    monkeypatch,
):
    chapter = await add_chapter(db_session)
    first = await add_exercise(db_session, chapter.id, "First lesson", 0)
    second = await add_exercise(
        db_session, chapter.id, "Second lesson", 1, requires_previous=True
    )
    third = await add_exercise(db_session, chapter.id, "Third lesson", 2)
    for exercise in (first, second, third):
        (tmp_path / exercise.html_filename).write_text(
            f"<title>{exercise.title}</title>", encoding="utf-8"
        )
    monkeypatch.setattr(main, "EXERCISES_DIRECTORY", tmp_path)

    progress = await client.get(
        f"/api/progress/chapters/{chapter.id}", headers=user_auth_headers
    )
    assert progress.json()["locked_by"] == {
        str(second.id): first.id,
        str(third.id): first.id,
    }

    locked_page = await client.get(
        f"/chapters/{chapter.id}/exercises/{second.id}",
        headers=user_auth_headers,
    )
    assert "Übung gesperrt" in locked_page.text
    assert 'id="exerciseFrame"' not in locked_page.text

    locked_content = await client.get(
        f"/exercise-content/{second.id}/{second.html_filename}",
        headers=user_auth_headers,
    )
    assert locked_content.status_code == 403

    locked_completion = await client.post(
        f"/api/progress/exercises/{second.id}/complete",
        headers=user_auth_headers,
    )
    assert locked_completion.status_code == 403

    completed_first = await client.post(
        f"/api/progress/exercises/{first.id}/complete",
        headers=user_auth_headers,
    )
    assert completed_first.status_code == 200

    updated_progress = await client.get(
        f"/api/progress/chapters/{chapter.id}", headers=user_auth_headers
    )
    assert updated_progress.json()["completed_ids"] == [first.id]
    assert updated_progress.json()["locked_by"] == {}

    available_content = await client.get(
        f"/exercise-content/{second.id}/{second.html_filename}",
        headers=user_auth_headers,
    )
    assert available_content.status_code == 200


@pytest.mark.anyio
async def test_progress_is_independent_for_each_user(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
    test_account_factory,
):
    chapter = await add_chapter(db_session)
    first = await add_exercise(db_session, chapter.id, "First lesson", 0)
    second = await add_exercise(
        db_session, chapter.id, "Second lesson", 1, requires_previous=True
    )

    await test_account_factory("second_progress_user")
    login = await client.post(
        "/api/accounts/token",
        json={"username": "second_progress_user", "password": "testpassword123"},
    )
    second_user_headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

    completed = await client.post(
        f"/api/progress/exercises/{first.id}/complete",
        headers=user_auth_headers,
    )
    assert completed.status_code == 200

    first_user_progress = await client.get(
        f"/api/progress/chapters/{chapter.id}", headers=user_auth_headers
    )
    second_user_progress = await client.get(
        f"/api/progress/chapters/{chapter.id}", headers=second_user_headers
    )

    assert first_user_progress.json()["locked_by"] == {}
    assert second_user_progress.json()["locked_by"] == {str(second.id): first.id}


@pytest.mark.anyio
async def test_task_exercise_requires_correct_answers_before_completion(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    chapter = await add_chapter(db_session)
    exercise = await add_exercise(db_session, chapter.id, "Answer lesson", 0)
    exercise.solution = ["Open Sesame", 7, True]
    await db_session.flush()
    url = f"/api/progress/exercises/{exercise.id}/complete"

    missing_answers = await client.post(url, headers=user_auth_headers)
    assert missing_answers.status_code == 400
    assert missing_answers.json()["detail"] == "Task answers are required"

    incorrect_answers = await client.post(
        url,
        headers=user_auth_headers,
        json={"answers": ["Open Sesame", 7, False]},
    )
    assert incorrect_answers.status_code == 400
    assert incorrect_answers.json()["detail"] == "Task answers are incorrect"

    correct_answers = await client.post(
        url,
        headers=user_auth_headers,
        json={"answers": [" open sesame ", 7.0, True]},
    )
    assert correct_answers.status_code == 200

    progress = await client.get(
        f"/api/progress/chapters/{chapter.id}", headers=user_auth_headers
    )
    assert progress.json()["completed_ids"] == [exercise.id]


@pytest.mark.anyio
async def test_vigenere_python_completion_unlocks_following_exercise(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    chapter = await add_chapter(db_session)
    previous = await add_exercise(db_session, chapter.id, "Previous lesson", 0)
    vigenere_python = await add_exercise(
        db_session,
        chapter.id,
        "Vigenère Python",
        1,
        requires_previous=True,
    )
    following = await add_exercise(
        db_session, chapter.id, "Following lesson", 2, requires_previous=True
    )
    vigenere_python.solution = next(
        item["solution"]
        for item in seed_database.EXERCISES
        if item["html_filename"] == "vigenere_python.html"
    )
    assert vigenere_python.solution == ["FRWMFEUEK", "GIB MIR DETAILS"]

    await client.post(
        f"/api/progress/exercises/{previous.id}/complete",
        headers=user_auth_headers,
    )
    progress_before = await client.get(
        f"/api/progress/chapters/{chapter.id}", headers=user_auth_headers
    )
    assert progress_before.json()["locked_by"] == {
        str(following.id): vigenere_python.id
    }

    completed = await client.post(
        f"/api/progress/exercises/{vigenere_python.id}/complete",
        headers=user_auth_headers,
        json={"answers": ["FRWMFEUEK", "GIB MIR DETAILS"]},
    )

    assert completed.status_code == 200
    progress_after = await client.get(
        f"/api/progress/chapters/{chapter.id}", headers=user_auth_headers
    )
    assert progress_after.json()["completed_ids"] == [
        previous.id,
        vigenere_python.id,
    ]
    assert progress_after.json()["locked_by"] == {}


@pytest.mark.anyio
async def test_progress_requires_an_active_chapter_and_learner_account(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
    user_auth_headers: dict[str, str],
):
    inactive_chapter = models.Chapter(
        title="Inactive progress chapter", position=-1, active=False
    )
    db_session.add(inactive_chapter)
    await db_session.commit()

    inactive_response = await client.get(
        f"/api/progress/chapters/{inactive_chapter.id}",
        headers=user_auth_headers,
    )
    missing_response = await client.get(
        "/api/progress/chapters/99999",
        headers=user_auth_headers,
    )
    admin_response = await client.get(
        f"/api/progress/chapters/{inactive_chapter.id}",
        headers=admin_auth_headers,
    )
    unauthenticated_response = await client.get(
        f"/api/progress/chapters/{inactive_chapter.id}"
    )

    assert inactive_response.status_code == 404
    assert inactive_response.json()["detail"] == "Chapter not found"
    assert missing_response.status_code == 404
    assert admin_response.status_code == 403
    assert admin_response.json()["detail"] == "User account required"
    assert unauthenticated_response.status_code == 401


@pytest.mark.anyio
async def test_free_exercise_completion_is_idempotent(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    chapter = await add_chapter(db_session)
    exercise = await add_exercise(db_session, chapter.id, "Free lesson", 0)
    url = f"/api/progress/exercises/{exercise.id}/complete"

    first_response = await client.post(url, headers=user_auth_headers)
    repeated_response = await client.post(url, headers=user_auth_headers)
    completions = await db_session.scalars(
        select(models.ExerciseCompletion).where(
            models.ExerciseCompletion.exercise_id == exercise.id
        )
    )

    assert first_response.status_code == 200
    assert first_response.json() == {"completed": True}
    assert repeated_response.status_code == 200
    assert repeated_response.json() == {"completed": True}
    assert len(completions.all()) == 1


@pytest.mark.anyio
async def test_completion_rejects_missing_or_inactive_exercises(
    client: AsyncClient,
    db_session: AsyncSession,
    user_auth_headers: dict[str, str],
):
    inactive_chapter = models.Chapter(
        title="Inactive completion chapter", position=-1, active=False
    )
    db_session.add(inactive_chapter)
    await db_session.flush()
    inactive_exercise = models.Exercise(
        title="Inactive lesson",
        html_filename="inactive-lesson.html",
        solution=[],
        chapter_id=inactive_chapter.id,
        position=0,
    )
    unassigned_exercise = models.Exercise(
        title="Unassigned lesson",
        html_filename="unassigned-lesson.html",
        solution=[],
        chapter_id=None,
        position=-1,
    )
    db_session.add_all([inactive_exercise, unassigned_exercise])
    await db_session.commit()

    inactive_response = await client.post(
        f"/api/progress/exercises/{inactive_exercise.id}/complete",
        headers=user_auth_headers,
    )
    unassigned_response = await client.post(
        f"/api/progress/exercises/{unassigned_exercise.id}/complete",
        headers=user_auth_headers,
    )
    missing_response = await client.post(
        "/api/progress/exercises/99999/complete",
        headers=user_auth_headers,
    )

    for response in (inactive_response, unassigned_response, missing_response):
        assert response.status_code == 404
        assert response.json()["detail"] == "Exercise not found"
