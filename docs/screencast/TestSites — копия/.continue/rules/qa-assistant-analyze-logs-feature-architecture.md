---
globs: "['app.py', 'integrations/logs_analysis_client.py',
  'templates/requirements_assessment.html']"
description: Изоляция модулей критична для QA Assistant — анализ логов должен
  быть независимым, безопасным и не зависеть от состояния других форм. Это
  позволяет тестировать, рефакторить и разворачивать модуль автономно.
alwaysApply: true
---

Для модуля "Анализ логов и ошибок" всегда создавать изолированный backend-клиент (logs_analysis_client.py), Flask endpoint (/api/analyze-logs), и frontend-вкладку с отдельной историей и modal-результатом. Не использовать совместно логику с другими модулями (например, requirements-assessment).