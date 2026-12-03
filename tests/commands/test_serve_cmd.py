# -*- coding: utf-8 -*-

from scout.commands import cli


def test_serve(mock_app):
    """Test the CLI command that runs the app"""

    runner = mock_app.test_cli_runner()
    assert runner

    # test the CLI command:
    result = runner.invoke(cli, ["serve", "--test"])
    assert result.exit_code == 0
    assert "Connection could be established" in result.output


def test_serve_is_threaded(mock_app, monkeypatch):
    """Test that the development server handles requests in threads, so that an idle browser
    connection does not block other requests"""

    calls = []
    monkeypatch.setattr("scout.commands.serve.run_simple", lambda **kwargs: calls.append(kwargs))

    runner = mock_app.test_cli_runner()
    result = runner.invoke(cli, ["serve"])

    assert result.exit_code == 0
    assert calls and calls[0]["threaded"] is True
    # Request threads have no app context, so the server needs the app object, not current_app
    assert calls[0]["application"] is mock_app
