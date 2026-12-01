"""Playwright E2E-tests mod det rigtige dashboard i Azure (som i opgave 2 og 3).

Testcases (V-modellen: beskrevet før koden blev skrevet):
  1. Test: HTTP sendes videre til HTTPS
     Handling: åbn http://<domæne>
     Forventet: ender på https://<domæne>/login
  2. Test: Dashboardet kan ikke ses uden login
     Handling: åbn https://<domæne>/
     Forventet: login-siden vises, ingen robotdata
  3. Test: Forkert password afvises
     Handling: log ind med forkert password
     Forventet: fejlbesked, man bliver på login-siden
  4. Test: Viewer kan se data men ikke styre
     Handling: log ind som viewer
     Forventet: status-kortet vises, ingen Start/Stop-knapper
  5. Test: Operator kan styre robotten
     Handling: log ind som operator, tryk Stop
     Forventet: "stop" sendt og vises i listen over kommandoer
  6. Test: API'et er lukket uden login
     Handling: GET /api/state uden cookie
     Forventet: 401

Kør:
    pip install pytest-playwright && playwright install firefox
    export DASHBOARD=https://patrulje-gruppe7.northeurope.cloudapp.azure.com
    export VIEWER_USER=... VIEWER_PW=... OPERATOR_USER=... OPERATOR_PW_WEB=...
    pytest tests/e2e --browser firefox
"""
import os
import re

import pytest
from playwright.sync_api import Page, expect

URL = os.environ.get("DASHBOARD", "https://localhost")
DOMAIN = URL.split("://", 1)[1]


def do_login(page: Page, user, pw):
    page.goto(f"{URL}/login")
    page.fill("#username", user)
    page.fill("#password", pw)
    page.click("button[type=submit]")


def test_http_redirects_to_https(page: Page):
    page.goto(f"http://{DOMAIN}/")
    expect(page).to_have_url(re.compile(r"^https://.*/login"))


def test_dashboard_requires_login(page: Page):
    page.goto(URL + "/")
    expect(page).to_have_url(re.compile(r"/login$"))
    expect(page.locator("#status-card")).to_have_count(0)


def test_wrong_password_shows_error(page: Page):
    do_login(page, os.environ["VIEWER_USER"], "helt-forkert-password")
    expect(page.locator(".error")).to_contain_text("Forkert brugernavn eller password")
    expect(page).to_have_url(re.compile(r"/login$"))


def test_viewer_sees_status_but_cannot_control(page: Page):
    do_login(page, os.environ["VIEWER_USER"], os.environ["VIEWER_PW"])
    expect(page.locator("#status-card")).to_be_visible()
    expect(page.locator("#online")).not_to_have_text("–")
    expect(page.locator("button[data-cmd]")).to_have_count(0)


def test_operator_can_send_stop(page: Page):
    do_login(page, os.environ["OPERATOR_USER"], os.environ["OPERATOR_PW_WEB"])
    page.click("button[data-cmd=stop]")
    expect(page.locator("#cmd-result")).to_contain_text("sendt")
    expect(page.locator("#commands")).to_contain_text("stop")
    page.screenshot(path="dashboard-operator.png", full_page=True)


def test_api_closed_without_login(page: Page):
    r = page.request.get(f"{URL}/api/state")
    assert r.status == 401
