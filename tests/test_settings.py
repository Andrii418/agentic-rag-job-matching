from requisight.settings import MODEL_NAME, Settings


def test_settings_come_from_the_file_and_the_environment(monkeypatch, tmp_path):
    file = tmp_path / ".env"
    file.write_text(
        "\ufeff# key\nCLOUDFLARE_ACCOUNT_ID = abc \nCLOUDFLARE_API_TOKEN='x=y'\nDATABASE_URL=\n", encoding="utf-8"
    )
    monkeypatch.setenv("DAILY_NEURONS", "100")
    settings = Settings.read(file)
    assert (settings.account, settings.token, settings.database) == ("abc", "x=y", "")
    assert (settings.model, settings.neurons) == (MODEL_NAME, 100)


def test_missing_file_leaves_everything_empty(tmp_path):
    assert Settings.read(tmp_path / "none") == Settings()
