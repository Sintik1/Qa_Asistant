"""Login page Page Object for the Flask templates."""

from __future__ import annotations

import os

from selenium.webdriver.common.by import By
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait

from .base_page import BasePage


class AuthPage(BasePage):
    EMAIL = (By.ID, "email")
    PASSWORD = (By.ID, "password")
    SUBMIT = (By.XPATH, "//button[@type='submit' and contains(., 'Войти')]")
    HOME_NAV = (By.ID, "nav-home")
    TASK_NAME = (By.ID, "task_name")

    def open_auth(self) -> AuthPage:
        self.open("/login")
        self.wait_visible(self.EMAIL)
        return self

    def login(self, email: str, password: str) -> AuthPage:
        last_err: Exception | None = None
        for _ in range(3):
            self.fill(self.EMAIL, email)
            self.fill(self.PASSWORD, password)
            self.wait_clickable(self.SUBMIT).click()
            try:
                WebDriverWait(self.driver, 20).until(
                    EC.visibility_of_element_located(self.TASK_NAME),
                )
                return self
            except Exception as exc:  # noqa: BLE001 — retry login on Auth/network flake
                last_err = exc
        if last_err:
            raise last_err
        return self

    def login_via_test_hook(self) -> AuthPage:
        self.open("/e2e-login")
        self.wait_visible(self.TASK_NAME)
        return self

    def ensure_logged_in(self) -> AuthPage:
        if os.environ.get("QA_ASSISTANT_BASE_URL"):
            email = os.environ.get("E2E_EMAIL", "demo.reviewer@qatest.local")
            password = os.environ.get("E2E_PASSWORD", "DemoReviewer-2026!")
            self.open("/")
            WebDriverWait(self.driver, 25).until(
                EC.any_of(
                    EC.visibility_of_element_located(self.EMAIL),
                    EC.visibility_of_element_located(self.TASK_NAME),
                )
            )
            if self.driver.find_elements(*self.EMAIL) and not self.driver.find_elements(*self.TASK_NAME):
                self.login(email, password)
            self.wait_visible(self.TASK_NAME)
            return self
        return self.login_via_test_hook()
