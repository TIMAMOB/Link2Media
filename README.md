# Telegram-бот: ссылка → MP3 / MP4

Асинхронный бот на aiogram 3 + yt-dlp + ffmpeg. Пользователь присылает ссылку на видео/аудио,
выбирает формат (`mp3` или `mp4`) — бот скачивает, конвертирует и отправляет файл в чат.

## Установка

Нужны Python 3.10+ и [ffmpeg](https://ffmpeg.org/download.html)
(Windows: `winget install Gyan.FFmpeg`, macOS: `brew install ffmpeg`, Linux: `apt install ffmpeg`).

```bash
git clone https://github.com/TIMAMOB/Link2Media/upload
cd Link2Media
python -m venv .venv
# Windows: .venv\Scripts\activate    Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
```

## Настройка

Получи токен у [@BotFather](https://t.me/BotFather), затем:

```bash
cp .env.example .env      # Windows: copy .env.example .env
```

и впиши токен в `.env` (этот файл в `.gitignore` и не попадёт в репозиторий).

| Переменная         | По умолчанию | Описание                                  |
|--------------------|--------------|-------------------------------------------|
| `BOT_TOKEN`        | —            | токен бота                                |
| `MAX_FILE_MB`      | 50           | максимальный размер отправляемого файла   |
| `MAX_DURATION_MIN` | 60           | максимальная длительность медиа           |
| `MAX_PARALLEL`     | 3            | число одновременных загрузок              |

## Запуск

```bash
python bot.py
```

## Использование

- Отправь ссылку → выбери формат кнопкой.
- Или сразу: `https://youtu.be/... mp3`.

## Особенности

- Загрузка идёт в потоке (`asyncio.to_thread`), бот не блокируется; одновременно не более `MAX_PARALLEL` загрузок, у одного пользователя — одна.
- Лимит Bot API на отправку файлов — 50 МБ; для MP4 формат подбирается так, чтобы уложиться в лимит, иначе — понятная ошибка.
- Ссылки на localhost/приватные сети отклоняются (защита от SSRF); плейлисты не скачиваются.
- Временные файлы удаляются после отправки.
- Для файлов больше 50 МБ можно поднять [локальный Bot API сервер](https://github.com/tdlib/telegram-bot-api) (лимит 2 ГБ) и поменять `MAX_FILE_MB`.

## Дисклеймер

Скачивайте только тот контент, на который у вас есть права, и соблюдайте условия использования сервисов.
