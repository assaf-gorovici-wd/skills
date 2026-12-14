"""Token handling, CLI validation and board disambiguation.

CLI tests pass ``--teams-file`` pointing at the synthetic ``acme`` config
(see conftest) rather than relying on the real committed ``config/teams.json``,
so they exercise ``sprint_metrics.main`` end to end without depending on which
real teams happen to be configured.
"""

from __future__ import annotations

import pytest
import sprint_metrics
from lib.exit_codes import ExitCode
from lib.jira_fetcher import match_boards, resolve_token

_BOARDS = [
    {"id": "1", "name": "HS - Core - Acme", "type": "scrum"},
    {"id": "2", "name": "HS - Core - Acme (with swimlanes)", "type": "scrum"},
    {"id": "3", "name": "HS - Platform - Stream", "type": "scrum"},
]


@pytest.mark.usefixtures("no_jira_tokens")
def test_missing_token_names_every_accepted_variable():
    with pytest.raises(ValueError, match="MCP_JIRA_TOKEN, JIRA_TOKEN, or JIRA_PAT"):
        resolve_token()


@pytest.mark.parametrize("env_var", ["MCP_JIRA_TOKEN", "JIRA_TOKEN", "JIRA_PAT"])
def test_any_token_variable_is_accepted(monkeypatch, no_jira_tokens, env_var):
    monkeypatch.setenv(env_var, "secret-pat")
    assert resolve_token() == "secret-pat"


def test_exact_board_name_beats_substring():
    matched = match_boards(_BOARDS, "HS - Core - Acme")
    assert [board["id"] for board in matched] == ["1"]


def test_substring_board_query_returns_every_candidate():
    matched = match_boards(_BOARDS, "acme")
    assert [board["id"] for board in matched] == ["1", "2"]


def test_empty_board_query_returns_everything():
    assert len(match_boards(_BOARDS, "")) == 3


def test_unknown_team_without_board_hints_is_a_validation_error(
    capsys, sample_teams_file
):
    code = sprint_metrics.main(
        ["--teams-file", str(sample_teams_file), "--team", "no-such-team", "--no-open"]
    )
    assert code == ExitCode.NOT_FOUND
    assert "Known teams: acme" in capsys.readouterr().err


def test_missing_team_is_a_validation_error(capsys, sample_teams_file):
    code = sprint_metrics.main(["--teams-file", str(sample_teams_file), "--no-open"])
    assert code == ExitCode.VALIDATION_ERROR
    assert "--team is required" in capsys.readouterr().err


def test_ad_hoc_team_without_board_or_sprint_is_rejected(
    capsys, no_jira_tokens, monkeypatch, sample_teams_file
):
    monkeypatch.setenv("MCP_JIRA_TOKEN", "secret-pat")
    code = sprint_metrics.main(
        [
            "--teams-file",
            str(sample_teams_file),
            "--team",
            "stream",
            "--display-name",
            "Stream",
            "--no-open",
        ]
    )
    assert code == ExitCode.VALIDATION_ERROR
    assert "no board configured" in capsys.readouterr().err


def test_print_team_entry_needs_no_token(capsys, no_jira_tokens, sample_teams_file):
    code = sprint_metrics.main(
        ["--teams-file", str(sample_teams_file), "--team", "acme", "--print-team-entry"]
    )
    assert code == ExitCode.OK
    assert '"display_name": "Acme Squad"' in capsys.readouterr().out


def test_list_teams_needs_no_token(capsys, no_jira_tokens, sample_teams_file):
    code = sprint_metrics.main(["--teams-file", str(sample_teams_file), "--list-teams"])
    assert code == ExitCode.OK
    assert "acme: Acme Squad" in capsys.readouterr().out


@pytest.mark.usefixtures("no_jira_tokens")
def test_missing_token_surfaces_as_a_validation_error(capsys, sample_teams_file):
    code = sprint_metrics.main(
        ["--teams-file", str(sample_teams_file), "--team", "acme", "--no-open"]
    )
    assert code == ExitCode.VALIDATION_ERROR
    assert "No Jira token found" in capsys.readouterr().err
