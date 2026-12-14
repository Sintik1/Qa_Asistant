"""Settings page Page Object for the Flask templates."""

from __future__ import annotations

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .base_page import BasePage


class SettingsPage(BasePage):
    SAVE_FLAG = (By.XPATH, "//button[@type='submit' and contains(., 'Сохранить флаг')]")
    PROVIDER = (By.ID, "provider")
    STATUS = (By.CSS_SELECTOR, "[role='status']")
    NAV_HOME = (By.ID, "nav-home")

    def open_settings(self) -> SettingsPage:
        self.open("/settings")
        self.wait_clickable(self.SAVE_FLAG)
        return self

    def mark_token_configured(self) -> SettingsPage:
        checkbox = self.driver.find_element(By.NAME, "has_api_token")
        if not checkbox.is_selected():
            checkbox.click()
        self.wait_clickable(self.SAVE_FLAG).click()
        return self

    def expect_saved(self) -> SettingsPage:
        WebDriverWait(self.driver, 15).until(
            EC.text_to_be_present_in_element(self.STATUS, "Флаг токена сохранён"),
        )
        return self

    def go_home(self) -> SettingsPage:
        self.wait_clickable(self.NAV_HOME).click()
        return self
