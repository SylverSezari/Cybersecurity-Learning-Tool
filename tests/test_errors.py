from datetime import UTC, datetime, timedelta

import jwt
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from config import settings


def expired_access_token() -> str:
    return jwt.encode(
        {
            "sub": settings.admin,
            "role": "admin",
            "exp": datetime.now(UTC) - timedelta(seconds=1),
        },
        settings.secret_key.get_secret_value(),
        algorithm=settings.algorithm,
    )


@pytest.mark.anyio
async def test_expired_page_session_redirects_to_expired_session_screen(
    client: AsyncClient,
):
    response = await client.get(
        "/chapters/1/exercises/1",
        headers={
            "Accept": "text/html",
            "Cookie": f"access_token={expired_access_token()}",
        },
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith("/session-expired")


@pytest.mark.anyio
async def test_missing_page_session_redirects_to_login(client: AsyncClient):
    response = await client.get(
        "/chapters/1/exercises/1",
        headers={"Accept": "text/html"},
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith("/login")


@pytest.mark.anyio
async def test_expired_home_session_redirects_to_expired_session_screen(
    client: AsyncClient,
):
    response = await client.get(
        "/",
        headers={
            "Accept": "text/html",
            "Cookie": f"access_token={expired_access_token()}",
        },
    )

    assert response.status_code == 303
    assert response.headers["location"].endswith("/session-expired")


@pytest.mark.anyio
async def test_session_expired_page_uses_shared_layout_and_links_to_login(
    client: AsyncClient,
):
    response = await client.get("/session-expired")

    assert response.status_code == 200
    assert 'class="site-header"' in response.text
    assert "Deine Anmeldung ist abgelaufen." in response.text
    assert 'href="http://test/login"' in response.text
    assert "Max-Age=0" in response.headers["set-cookie"]


@pytest.mark.anyio
async def test_api_unauthorized_responses_remain_json(
    client: AsyncClient,
):
    response = await client.get(
        "/api/accounts/session",
        headers={
            "Accept": "text/html",
            "Cookie": f"access_token={expired_access_token()}",
        },
    )

    assert response.status_code == 401
    assert response.json()["detail"] == "Invalid or expired authentication token"


@pytest.mark.anyio
async def test_browser_not_found_uses_error_page(client: AsyncClient):
    response = await client.get(
        "/page-that-does-not-exist",
        headers={"Accept": "text/html"},
    )

    assert response.status_code == 404
    assert "Die angeforderte Seite wurde nicht gefunden." in response.text


@pytest.mark.anyio
async def test_subpath_prefix_applies_to_templates_redirects_and_assets(
    client: AsyncClient,
    admin_auth_headers: dict[str, str],
    monkeypatch,
):
    from pathlib import Path
    import challenge_pages
    import main

    subpath = "/Cybersecurity-Learning-Tool"
    monkeypatch.setattr(main.app, "root_path", subpath)
    monkeypatch.setattr(main.settings, "root_path", subpath)
    monkeypatch.setitem(main.templates.env.globals, "root_path", subpath)
    monkeypatch.setitem(challenge_pages.templates.env.globals, "root_path", subpath)

    login_response = await client.get("/login")
    assert login_response.status_code == 200
    assert f'<meta name="root-path" content="{subpath}">' in login_response.text
    assert f'href="http://test{subpath}/static/css/theme.css"' in login_response.text
    assert 'window.appUrl("/login")' in login_response.text

    logout_response = await client.get("/logout", follow_redirects=False)
    assert logout_response.status_code == 303
    assert logout_response.headers["location"] == f"{subpath}/login"
    assert f"Path={subpath}" in logout_response.headers["set-cookie"]

    challenge_response = await client.get("/challenge", headers=admin_auth_headers)
    assert challenge_response.status_code == 200
    assert f'<meta name="root-path" content="{subpath}">' in challenge_response.text
    assert f'href="http://test{subpath}/"' in challenge_response.text

    templates_dir = Path(__file__).resolve().parent.parent / "templates"
    for subfolder in ("exercises", "challenges"):
        for html_file in (templates_dir / subfolder).glob("*.html"):
            content = html_file.read_text(encoding="utf-8")
            assert 'href="/static/' not in content, html_file.name
            assert 'src="/static/' not in content, html_file.name


@pytest.mark.anyio
async def test_subpath_cookie_takes_precedence_over_stale_root_cookie(
    client: AsyncClient,
    db_session: AsyncSession,
    admin_auth_headers: dict[str, str],
    user_auth_headers: dict[str, str],
    tmp_path,
    monkeypatch,
):
    import main
    import models

    chapter = models.Chapter(title="Cookie order chapter", position=0, active=True)
    db_session.add(chapter)
    await db_session.commit()
    first = models.Exercise(
        title="Intro lesson",
        html_filename="intro.html",
        solution=[],
        requires_previous=False,
        chapter_id=chapter.id,
        position=0,
    )
    second = models.Exercise(
        title="Locked lesson",
        html_filename="locked.html",
        solution=[42],
        requires_previous=True,
        chapter_id=chapter.id,
        position=1,
    )
    db_session.add_all([first, second])
    await db_session.commit()
    (tmp_path / "intro.html").write_text("<h1>Intro</h1>", encoding="utf-8")
    (tmp_path / "locked.html").write_text("<h1>Locked</h1>", encoding="utf-8")
    monkeypatch.setattr(main, "EXERCISES_DIRECTORY", tmp_path)

    user_token = user_auth_headers["Authorization"].split(" ", 1)[1]
    admin_token = admin_auth_headers["Authorization"].split(" ", 1)[1]
    response = await client.get(
        f"/chapters/{chapter.id}/exercises/{first.id}",
        headers={"Cookie": f"access_token={user_token}; access_token={admin_token}"},
    )

    assert response.status_code == 200
    assert 'id="completeExercise"' in response.text
    assert "Als abgeschlossen markieren" in response.text
    assert "Gesperrt" in response.text


