import asyncio

import httpx

from backend.app.main import app


def post(path, payload):
    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver",
        ) as client:
            return await client.post(path, json=payload)

    return asyncio.run(request())


def minimal_request():
    return {
        "period": "sepjun",
        "teachers": {"ana": {"courses": [1], "subjects": ["Lengua"]}},
        "curriculum": [{"group": "1.ºA", "subject": "Lengua", "sessions_required": 1}],
        "workers": 1,
    }


def test_validate_and_solve_publish_a_complete_schedule():
    payload = minimal_request()
    validation = post("/validate", payload)
    assert validation.status_code == 200
    assert validation.json() == {"valid": True, "diagnostics": []}
    response = post("/solve", payload)
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["status"] == "OPTIMAL"
    assert result["requested_sessions"] == result["placed_sessions"] == 1
    assert result["assignments"][0]["teacher"] == "ana"
    assert result["metrics"]["official_minutes_deviation"] == 165
    assert len(result["score"]) == 11


def test_api_keeps_invalid_input_unknown_and_transport_errors_distinct():
    payload = minimal_request()
    payload["teachers"]["ana"]["enabled"] = False
    result = post("/validate", payload).json()
    assert not result["valid"]
    assert result["diagnostics"][0]["code"] == "no_available_placement"
    assert post("/solve", payload).json()["status"] == "INFEASIBLE"

    payload["teachers"]["ana"]["enabled"] = True
    assert post("/solve", {**payload, "time_limit_seconds": 0}).json()["status"] == "UNKNOWN"
    assert post("/solve", {**payload, "time_limit_seconds": -1}).status_code == 422
    duplicate = payload["curriculum"] * 2
    assert post("/validate", {**payload, "curriculum": duplicate}).status_code == 422


def test_root_serves_the_editor_css_and_modules_on_the_api_origin(tmp_path, monkeypatch):
    # File lookup must depend on the application path, not the server's working directory.
    monkeypatch.chdir(tmp_path)

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://127.0.0.1:8000",
        ) as client:
            root = await client.get("/")
            assert root.status_code == 200
            assert root.headers["content-type"].startswith("text/html")
            assert "<title>ClaustroSync" in root.text
            for path, mime in (("/assets/styles.css", "text/css"),
                               ("/assets/js/app.mjs", "text/javascript")):
                assert path in root.text
                resource = await client.get(path)
                assert resource.status_code == 200
                assert resource.headers["content-type"].startswith(mime)
            assert (await client.get("/health")).json() == {"status": "ok"}
            assert (await client.get("/configuration")).status_code == 200
            assert (await client.post("/validate", json=minimal_request())).json()["valid"]
            assert (await client.post("/solve", json=minimal_request())).json()["placed_sessions"] == 1

    asyncio.run(request())


def test_editor_serves_assets_and_real_curriculum_for_both_periods():
    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver",
        ) as client:
            landing = await client.get("/")
            script = await client.get("/assets/js/app.mjs")
            configuration = await client.get("/configuration")
            return landing, script, configuration

    landing, script, configuration = asyncio.run(request())
    assert landing.status_code == script.status_code == configuration.status_code == 200
    assert "/assets/js/app.mjs" in landing.text
    config = configuration.json()
    assert len(config["groups"]) == 18
    for period, capacity in (("octmay", 30), ("sepjun", 20)):
        data = config["periods"][period]
        assert len(data["slots"]) == capacity
        for grade in data["curriculum"].values():
            assert sum(row["sessions_required"] for row in grade) == capacity
    language = [next(row for row in config["periods"][p]["curriculum"]["1"] if row["subject"] == "Lengua")
                for p in ("octmay", "sepjun")]
    assert [row["sessions_required"] for row in language] == [5, 4]
    assert {row["weekly_minutes_required"] for row in language} == {225}


def test_teacher_options_and_strict_coverage_flow():
    payload = minimal_request()
    payload["require_teacher_coverage"] = True
    assert post("/teacher-options", payload).json() == {"ana": [{"group": "1.ºA", "subject": "Lengua"}]}
    missing = post("/validate", payload).json()
    assert not missing["valid"]
    assert missing["diagnostics"][0]["code"] == "uncovered_relation"
    assert post("/solve", payload).json()["status"] == "INFEASIBLE"
    assigned = post("/assign-teachers", payload).json()
    assert assigned["complete"]
    assert assigned["assignments"] == [{"group": "1.ºA", "subject": "Lengua", "teacher": "ana"}]
    assert "slot" not in assigned["assignments"][0]
    payload["assigned_teachers"] = [{"group": "1.ºA", "subject": "Lengua", "teachers": ["ana"]}]
    assert post("/validate", payload).json() == {"valid": True, "diagnostics": []}
    assert post("/assign-teachers", payload).json()["assignments"] == []


def test_review_edit_and_pdf_routes_use_the_same_session_list():
    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver",
        ) as client:
            plan = minimal_request()
            generated = (await client.post("/solve", json=plan)).json()
            assignments = generated["assignments"]
            target = {"day": 2, "number": 1}
            draft = {"plan": plan, "assignments": assignments}
            moved = (await client.post("/review", json={
                **draft, "action": "move", "session_id": assignments[0]["id"], "target": target,
            })).json()
            assert moved["issues"] == []
            assert moved["assignments"][0]["slot"] == target
            response = await client.post("/export-pdf", json={
                "schedule": {**draft, "assignments": moved["assignments"]},
                "school_year": "2026–2027", "targets": [{"kind": "group", "id": "1.ºA"}],
            })
            return response

    response = asyncio.run(request())
    assert response.status_code == 200
    assert response.headers["content-type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")


def test_initial_configuration_has_school_roster_and_separate_duplicate_ids():
    from backend.app.frontend_config import editor_configuration

    config = editor_configuration()
    staff = config["teachers"]
    from backend.app.centre_config import current_school_year

    assert config["school_year"] == current_school_year()
    assert len(staff) == len({teacher["id"] for teacher in staff}) == 29
    assert staff[0]["name"] == "Mario A."
    assert staff[-1]["name"] == "Pablo V."
    assert [teacher["name"] for teacher in staff].count("Amparo P.") == 2
    assert all(set(teacher) == {"id", "name"} for teacher in staff)


def test_optional_school_logo_is_served_only_when_configured(tmp_path, monkeypatch):
    from backend.app import centre_config

    file = tmp_path / "school-logo.png"
    monkeypatch.setattr(centre_config, "LOGO_FILE", file)

    async def request():
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://testserver",
        ) as client:
            assert (await client.get("/configuration")).json()["school_logo_url"] is None
            assert (await client.get("/school-logo")).status_code == 404
            file.write_bytes(b"example PNG fixture")
            assert (await client.get("/configuration")).json()["school_logo_url"] == "/school-logo"
            response = await client.get("/school-logo")
            assert response.headers["content-type"] == "image/png"
            assert response.content == file.read_bytes()

    asyncio.run(request())


def test_proposal_endpoint_reports_missing_tutor_without_running_timetable_solver(monkeypatch):
    from backend.app import teacher_allocation

    def no_generation(*args, **kwargs):
        raise AssertionError("The proposal must not generate a timetable")

    monkeypatch.setattr(teacher_allocation, "solve_plan", no_generation)
    response = post("/teacher-proposal", minimal_request())
    assert response.status_code == 200
    result = response.json()["allocation"]
    assert result["assignments"] == []
    assert len(result["uncovered"]) == 1

    locked = minimal_request()
    locked["assigned_teachers"] = [{"group": "1.ºA", "subject": "Lengua", "teachers": ["ana"]}]
    result = post("/teacher-proposal", locked).json()["allocation"]
    assert result["complete"] and not result["assignments"]


def test_completion_endpoint_returns_and_preserves_partial_progress_when_time_runs_out(monkeypatch):
    import backend.app.main as api

    allocator = api.complete_teacher_allocation

    def without_optimization(plan, **kwargs):
        return allocator(plan, seconds=0, **kwargs)

    monkeypatch.setattr(api, "complete_teacher_allocation", without_optimization)
    payload = {
        "period": "sepjun", "prefer_group_tutors": True,
        "teachers": {"a": {"courses": [1], "specialties": ["EF"]},
                     "b": {"courses": [1], "specialties": ["Música"]}},
        "curriculum": [
            {"group": "1.ºA", "subject": "EF", "sessions_required": 1},
            {"group": "1.ºB", "subject": "Música", "sessions_required": 1},
            {"group": "2.ºA", "subject": "EF", "sessions_required": 1},
        ],
        "assigned_teachers": [{"group": "1.ºA", "subject": "EF", "teachers": ["a"]}],
    }
    result = post("/assign-teachers", payload).json()
    assert result["timed_out"] and result["status"] == "partial"
    assert result["assignments"] == [{"group": "1.ºB", "subject": "Música", "teacher": "b"}]
    assert len(result["uncovered"]) == 1
    assert result["uncovered"][0]["code"] == "no_teacher_for_course"
