---
globs: "['integrations/*.py']"
description: ИИ агент API требует определённую структуру JSON-запроса.
  Использование правильного payload критично для успешного вызова API без ошибок
  422/500.
alwaysApply: true
---

Все API-вызовы в проекте должны использовать структуру payload из leopold_assessment_client.py (с uuid, chat.model, contents, system_prompt и т.д.), а не упрощённую {model, messages}. Это обеспечивает совместимость с ИИ агентом API (https://ai.rt.ru/api/1.0/llama/chat).