# Тайный Санта

[Открыть сайт](https://nikitasanta.pythonanywhere.com/)

Курсовой проект на Python, Flask и SQLite. Организатор создаёт игру и отправляет друзьям ссылку. Участники заполняют вишлисты. Когда соберутся хотя бы три человека, организатор может указать исключения и провести жеребьёвку.

## Локальный запуск

В папке проекта выполни команды для macOS или Linux.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python app.py
```

Открой [localhost:8080](http://localhost:8080/). База данных создаётся при первом запуске.
