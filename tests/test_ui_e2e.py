"""UI checks for the Flask pages. The fixture starts Flask; Vite is not used."""

from __future__ import annotations

from pathlib import Path

import pytest
from pages.auth_page import AuthPage
from pages.home_page import HomePage
from pages.settings_page import SettingsPage
from selenium.webdriver.common.by import By


@pytest.mark.ui
def test_unauthenticated_root_shows_login(driver, base_url: str):
    AuthPage(driver, base_url).open("/")
    AuthPage(driver, base_url).wait_visible(AuthPage.EMAIL)
    assert "app-nav" not in driver.page_source


@pytest.mark.ui
class TestUserScenarios:
    def test_settings_page_shows_token_flag_controls(self, logged_in, base_url: str):
        page = SettingsPage(logged_in, base_url).open_settings()
        assert page.wait_clickable(SettingsPage.SAVE_FLAG).is_displayed()
        assert page.wait_visible(SettingsPage.PROVIDER).is_displayed()
        assert "Настройки" in logged_in.page_source
        page.mark_token_configured().expect_saved().go_home()
        HomePage(logged_in, base_url).wait_visible(HomePage.TASK_NAME)

    def test_home_generate_success(self, logged_in, base_url: str, sample_md_file: Path):
        (
            HomePage(logged_in, base_url)
            .open_home()
            .upload_requirements(sample_md_file)
            .expect_file_selected("requirements.md")
            .set_task_name("CRM-E2E")
            .generate()
            .expect_results()
        )

    def test_generate_without_file_is_blocked_by_the_form(self, logged_in, base_url: str):
        home = HomePage(logged_in, base_url).open_home()
        field = home.wait_visible(HomePage.REQUIREMENTS)
        assert field.get_attribute("required") is not None
        home.generate()
        home.wait_visible(HomePage.TASK_NAME)
        assert "Загрузите файл требований." not in logged_in.page_source

    def test_invalid_format_rejected(self, logged_in, base_url: str, tmp_path: Path):
        bad = tmp_path / "notes.txt"
        bad.write_text("nope", encoding="utf-8")
        (
            HomePage(logged_in, base_url)
            .open_home()
            .upload_requirements(bad)
            .generate()
            .expect_alert_contains("Поддерживаются только PDF, DOCX, DOC и Markdown")
        )

    def test_empty_file_shows_empty_error(self, logged_in, base_url: str, tmp_path: Path):
        empty = tmp_path / "empty.md"
        empty.write_bytes(b"")
        (
            HomePage(logged_in, base_url)
            .open_home()
            .upload_requirements(empty)
            .generate()
            .expect_alert_contains("Файл не содержит текста")
        )


@pytest.mark.ui
def test_narrow_screen_wraps_the_nav(logged_in, base_url: str):
    logged_in.set_window_size(390, 844)
    home = HomePage(logged_in, base_url).open_home()
    nav = home.wait_visible(HomePage.NAV)
    assert nav.size["height"] > 48
    overflows = logged_in.execute_script(
        "return document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"
    )
    assert overflows is False
    logged_in.find_element(By.ID, "nav-settings").click()
    SettingsPage(logged_in, base_url).wait_visible(SettingsPage.PROVIDER)


@pytest.mark.ui
def test_nav_reaches_chat_and_logs(logged_in, base_url: str):
    HomePage(logged_in, base_url).open_home()
    logged_in.find_element(By.ID, "nav-chat").click()
    HomePage(logged_in, base_url).wait_visible((By.ID, "question"))
    logged_in.find_element(By.ID, "nav-logs").click()
    HomePage(logged_in, base_url).wait_visible((By.ID, "log_text"))
    assert "app_nav.css" in logged_in.page_source
