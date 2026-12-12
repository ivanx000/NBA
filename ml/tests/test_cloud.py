"""The cloud daily path must never touch stats.nba.com (it blocks GitHub's IP ranges)."""

import pandas as pd

from tipoff import cli


def test_cloud_update_uses_only_cdn(monkeypatch, tmp_path):
    from tipoff import state
    from tipoff.ingest import cdn_box, nba_cdn, nba_stats, stage

    def forbidden(*args, **kwargs):
        raise AssertionError("stats.nba.com must not be called in cloud mode")

    monkeypatch.setattr(nba_stats, "ingest_stats", forbidden)
    monkeypatch.setattr(nba_stats, "nba_api_fetcher", forbidden)

    staged = tmp_path / "staged"
    staged.mkdir()
    pd.DataFrame({"game_id": ["0022600001"]}).to_parquet(staged / "games.parquet")
    monkeypatch.setattr("tipoff.config.STAGED_DIR", staged)
    schedule = pd.DataFrame({"game_id": ["0022600001", "0022600002"], "status": ["final", "final"],
                             "game_date": ["2026-10-21", "2026-10-22"], "season": "2026-27",
                             "is_neutral": False})  # fmt: skip
    calls = []
    monkeypatch.setattr(state, "pull_staged", lambda engine: {"through": "2026-10-21"})
    monkeypatch.setattr(state, "push_staged", lambda engine: calls.append("push"))
    monkeypatch.setattr(nba_cdn, "ingest_schedule", lambda: schedule)
    monkeypatch.setattr(nba_cdn, "ingest_scoreboard", lambda: pd.DataFrame())

    def fake_boxscores(todo):
        calls.append(list(todo["game_id"]))
        return "t", "p"

    monkeypatch.setattr(cdn_box, "ingest_boxscores", fake_boxscores)
    monkeypatch.setattr(stage, "stage_incremental", lambda t, p: calls.append("stage") or {})

    cli._cloud_update(engine=None)
    assert calls == [["0022600002"], "stage", "push"]


def test_cloud_player_steps_never_import_stats_nba():
    """`daily --cloud` also projects players and fills results, and the weekly retrain refits both
    models in the cloud; those modules read staged data and the database only."""
    import inspect

    from tipoff.features import players as features
    from tipoff.models import retrain
    from tipoff.predict import players as predict
    from tipoff.publish import players as publish

    for module in (features, predict, publish, retrain):
        assert "nba_stats" not in inspect.getsource(module), module.__name__


def test_injury_report_path_never_touches_stats_nba():
    """The cloud job fetches the injury report itself: those modules must not reach
    stats.nba.com (they use the ak-static.cms.nba.com PDF host only)."""
    import inspect

    from tipoff.features import injury
    from tipoff.ingest import injury_report

    for module in (injury, injury_report):
        src = inspect.getsource(module)
        assert "nba_stats" not in src and "stats.nba.com" not in src.replace(
            "not stats.nba.com", ""
        ), module.__name__
    assert injury_report.BASE_URL.startswith("https://ak-static.cms.nba.com/")


def test_live_job_uses_only_cdn_live_json():
    """The game-night job (`tipoff live`, GitHub Actions) and the play-by-play staging read
    cdn.nba.com's live JSON only, never stats.nba.com."""
    import inspect

    from tipoff.ingest import pbp
    from tipoff.models import live as model
    from tipoff.predict import live

    for module in (live, model, pbp):
        src = inspect.getsource(module)
        assert "nba_stats" not in src and "stats.nba.com" not in src, module.__name__
    assert pbp.PBP_URL.startswith("https://cdn.nba.com/static/json/liveData/")


def test_refresh_waits_for_the_evening_snapshot(monkeypatch, capsys):
    from datetime import date, datetime

    from tipoff import cli
    from tipoff.ingest import injury_report

    class Early(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 11, 20, 16, 0, tzinfo=tz)

    monkeypatch.setattr("datetime.datetime", Early)
    monkeypatch.setattr(cli, "_cloud_update", lambda engine: (_ for _ in ()).throw(AssertionError))
    cli._refresh(date(2026, 11, 20), cli.DbTarget.dev, None, cloud=True)
    assert "not yet" in capsys.readouterr().out
    assert injury_report.SNAPSHOTS["pm"].hour == 17


def test_refresh_on_a_day_without_games_publishes_nothing(monkeypatch, tmp_path, capsys):
    """The evening report can arrive on a day with no games (2026-12-11): predict writes no file,
    and the refresh ends cleanly instead of failing in publish."""
    from datetime import date, datetime

    from tipoff import config

    class Evening(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 11, 18, 0, tzinfo=tz)

    pushed = []
    monkeypatch.setattr("datetime.datetime", Evening)
    monkeypatch.setattr(config, "STAGED_DIR", tmp_path / "staged")
    monkeypatch.setattr(config, "PREDICTIONS_DIR", tmp_path / "predictions")
    monkeypatch.setattr(cli, "_cloud_update", lambda engine: None)
    monkeypatch.setattr(cli, "sync", lambda target: None)
    monkeypatch.setattr(cli, "predict", lambda **kwargs: True)  # report staged, no games
    monkeypatch.setattr(cli, "_push_injuries", lambda engine: pushed.append(True))
    monkeypatch.setattr(cli, "publish", lambda **kwargs: (_ for _ in ()).throw(AssertionError))
    cli._refresh(date(2026, 12, 11), cli.DbTarget.dev, None, cloud=True)
    assert pushed == [True]
    assert "nothing to publish" in capsys.readouterr().out


def test_season_odds_never_touch_stats_nba():
    """`daily --cloud` runs the season simulator: staged data, cdn schedule and Postgres only."""
    import inspect

    from tipoff.publish import odds
    from tipoff.simulate import backtest, bracket, season, tiebreak

    for module in (odds, season, bracket, tiebreak, backtest):
        assert "nba_stats" not in inspect.getsource(module), module.__name__


def test_monitor_never_touches_stats_nba():
    """`tipoff monitor` runs in GitHub Actions: Postgres and the staged history only."""
    import inspect

    from tipoff.publish import monitor

    src = inspect.getsource(monitor)
    assert "nba_stats" not in src and "stats.nba.com" not in src
    assert "requests" not in src and "http" not in src.lower().replace("github", "")
