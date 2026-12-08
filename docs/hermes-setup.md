# Задание для Hermes

Настрой MCP-сервер `consultant` и установи навык `consult-on-doubt` в активном профиле Hermes. Выполни шаги на машине, где запускается MCP stdio, под пользователем Hermes. Сохрани выбранную основную модель и настройки остальных инструментов. При повторном запуске обнови существующую установку.

## 1. Подготовь локальные программы

Найди уже установленный checkout `maximgrigorov/claude-consultant`. Для чистого checkout на ветке main выполни `git pull --ff-only`. Если там есть локальные изменения или другая рабочая ветка, используй отдельный чистый checkout. При новой установке выполни:

```bash
git clone https://github.com/maximgrigorov/claude-consultant.git "$HOME/claude-consultant"
cd "$HOME/claude-consultant"
```

В каталоге выбранного checkout выполни:

```bash
python3 --version  # требуется Python 3.11 или новее
python3 -m venv venv
venv/bin/python -m pip install -e .
command -v claude
```

Если Claude Code отсутствует, установи его [по инструкции Anthropic](https://code.claude.com/docs/en/setup) для текущей платформы. Выясни состояние входа командой `claude auth status`. В выводе ожидаются `loggedIn: true` и `authMethod: claude.ai`. Если нужен вход, подготовь остальную конфигурацию и попроси владельца выполнить `claude auth login` под тем же пользователем и выбрать Team. Не запрашивай токен в чате.

## 2. Зарегистрируй stdio-сервер

Найди config.yaml активного профиля (обычно `~/.hermes/config.yaml`). Добавь или обнови только `mcp_servers.consultant`, сохранив соседние записи. Подставь реальные абсолютные пути. Если Hermes запущен как служба или в контейнере, проверь доступность путей из этого процесса. Для нестандартного пути к CLI задай в `env.PATH` полный PATH с каталогом `claude` и системными каталогами.

```yaml
mcp_servers:
  consultant:
    command: /ABS/claude-consultant/venv/bin/claude-consultant
    timeout: 120
    env:
      CONSULTANT_BACKEND: claude-cli
      CONSULTANT_ENABLE_CODEX: "0"
      LOG_DIR: /ABS/claude-consultant/logs
```

Для этой установки используй stdio без systemd-юнита проекта. На новой установке оставь Codex выключенным. Если владелец уже явно включил Codex, сохрани его выбор. По отдельной просьбе владельца можно проверить `codex login status` для ChatGPT и выставить `CONSULTANT_ENABLE_CODEX: "1"`.

## 3. Установи навык и проверь результат

Установи навык в том же профиле:

```bash
hermes skills install maximgrigorov/claude-consultant/skills/consult-on-doubt
```

Если версия Hermes не поддерживает установку по пути GitHub, скопируй каталог `skills/consult-on-doubt` из checkout в каталог `skills/` активного профиля. При повторном запуске сравни установленный SKILL.md с версией из checkout и обнови его, сохранив пользовательские правки.

1. Выполни `hermes mcp test consultant`. Перезагрузи инструменты через `/reload mcp` в Hermes либо начни новую сессию. Проверь видимость навыка в каталоге skills и `mcp_consultant_consult_claude` среди инструментов. При стандартной настройке Codex отсутствует.
2. После подтверждения входа вызови инструмент Claude один раз с `problem="Ответь одним словом: готов"` и пустым контекстом. Это проверяет полный маршрут и расходует небольшой объём лимита Team. При ошибке не переключайся на API.
3. Сообщи владельцу профиль, каталог установки и отдельно результаты обнаружения инструмента и живого вызова. Если требуется интерактивный вход или перезапуск сессии, укажи конкретный оставшийся шаг.

[Справка Hermes по MCP](https://hermesagent.com/docs/user-guide/features/mcp) · [Справка по навыкам](https://hermesagent.com/docs/user-guide/features/skills)
