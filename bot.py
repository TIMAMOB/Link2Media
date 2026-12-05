import asyncio
import logging
import os
import shutil

from aiogram import Bot, Dispatcher, F, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, FSInputFile, Message
from aiogram.utils.keyboard import InlineKeyboardBuilder
from aiogram.utils.formatting import Bold, Text
from dotenv import load_dotenv

from downloader import DownloadFailed, download, extract_url, is_public_url

load_dotenv()

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
MAX_FILE_MB = int(os.getenv("MAX_FILE_MB", "50"))  # лимит Bot API на отправку — 50 МБ
MAX_DURATION_MIN = int(os.getenv("MAX_DURATION_MIN", "60"))
MAX_PARALLEL = int(os.getenv("MAX_PARALLEL", "3"))

MAX_BYTES = MAX_FILE_MB * 1024 * 1024
MAX_DURATION = MAX_DURATION_MIN * 60

router = Router()
semaphore = asyncio.Semaphore(MAX_PARALLEL)
busy_users: set[int] = set()
log = logging.getLogger("bot")


class Flow(StatesGroup):
    choosing_format = State()


def format_keyboard():
    kb = InlineKeyboardBuilder()
    kb.button(text="🎵 MP3 (аудио)", callback_data="fmt:mp3")
    kb.button(text="🎬 MP4 (видео)", callback_data="fmt:mp4")
    kb.button(text="✖ Отмена", callback_data="fmt:cancel")
    kb.adjust(2, 1)
    return kb.as_markup()


@router.message(CommandStart())
@router.message(Command("help"))
async def cmd_start(message: Message):
    await message.answer(
        "Пришли ссылку на видео или аудио (YouTube, TikTok, Instagram, VK, SoundCloud и др.), "
        "и я конвертирую её в <b>MP3</b> или <b>MP4</b>.\n\n"
        "Можно сразу указать формат: <code>https://... mp3</code>\n"
        f"Лимиты: до {MAX_FILE_MB} МБ и {MAX_DURATION_MIN} мин."
    )


@router.message(F.text)
async def on_text(message: Message, state: FSMContext):
    url = extract_url(message.text)
    if not url:
        await message.answer("Не вижу ссылки. Пришли URL, начинающийся с http:// или https://")
        return

    rest = message.text.replace(url, "").lower().split()
    fmt = next((w for w in rest if w in ("mp3", "mp4")), None)

    if not await is_public_url(url):
        await message.answer("Эта ссылка недоступна или не поддерживается.")
        return

    if fmt:
        await state.clear()
        await process(message, url, fmt)
        return

    await state.set_state(Flow.choosing_format)
    await state.update_data(url=url)
    await message.answer("Выбери формат:", reply_markup=format_keyboard())


@router.callback_query(Flow.choosing_format, F.data.startswith("fmt:"))
async def on_format(call: CallbackQuery, state: FSMContext):
    choice = call.data.split(":", 1)[1]
    data = await state.get_data()
    await state.clear()
    url = data.get("url")

    if choice == "cancel" or not url:
        await call.message.edit_text("Отменено." if choice == "cancel" else "Ссылка устарела, пришли её снова.")
        await call.answer()
        return

    await call.message.delete()
    await call.answer()
    await process(call.message, url, choice, user_id=call.from_user.id)


@router.callback_query(F.data.startswith("fmt:"))
async def on_stale_callback(call: CallbackQuery):
    await call.answer("Кнопка устарела, пришли ссылку заново.", show_alert=True)


async def process(message: Message, url: str, fmt: str, user_id: int | None = None):
    user_id = user_id or message.from_user.id
    if user_id in busy_users:
        await message.answer("Дождись завершения предыдущей загрузки.")
        return

    busy_users.add(user_id)
    status = await message.answer("⏳ Жду очереди..." if semaphore.locked() else "⏳ Скачиваю...")
    media = None
    try:
        async with semaphore:
            await status.edit_text(f"⏳ Скачиваю и конвертирую в {fmt.upper()}...")
            media = await download(url, fmt, MAX_BYTES, MAX_DURATION)

        await status.edit_text("📤 Отправляю...")
        file = FSInputFile(media.path, filename=f"{media.title[:80]}.{fmt}")
        caption = Text(Bold(media.title[:200])).as_html()
        if fmt == "mp3":
            await message.answer_audio(
                file, title=media.title[:64], duration=media.duration, caption=caption
            )
        else:
            await message.answer_video(
                file, duration=media.duration, supports_streaming=True, caption=caption
            )
        await status.delete()
    except DownloadFailed as e:
        await status.edit_text(f"❌ {e}")
    except Exception:
        log.exception("Ошибка при обработке %s", url)
        await status.edit_text("❌ Что-то пошло не так. Попробуй другую ссылку или позже.")
    finally:
        busy_users.discard(user_id)
        if media:
            media.cleanup()


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    if not BOT_TOKEN:
        raise SystemExit("Задай BOT_TOKEN в .env (см. .env.example)")
    if not shutil.which("ffmpeg"):
        raise SystemExit("Не найден ffmpeg. Установи его (Windows: winget install Gyan.FFmpeg) и перезапусти терминал.")

    bot = Bot(BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(router)
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
