#!/usr/bin/env python3
"""Запуск QA Assistant (обёртка для совместимости)."""
import os
import runpy

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(PROJECT_ROOT)
runpy.run_path(os.path.join(PROJECT_ROOT, "run_app.py"), run_name="__main__")
