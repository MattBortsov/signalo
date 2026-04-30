from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from sqlalchemy import func, select

from bot.fsm.states import SettingsWizard
from shared.database import async_session_factory
from shared.models import DeliveryQueue, Subscription, User

WORK_FORMAT_CHOICES = ("remote", "hybrid", "office")
SENIORITY_CHOICES = ("intern", "junior", "middle", "senior", "lead")
DONE_CALLBACK = "toggle:done"
TOGGLE_PREFIX = "toggle:"
DEFAULT_PROFILE_NAME = "default"
NOT_STARTED_TEXT = "Сначала отправьте /start."

STEP_PROMPTS = {
    "include_keywords": "Шаг 1/6 — Ключевые слова для включения\nТекущие: {current}\nОтправьте список через запятую (или /cancel для выхода).",
    "exclude_keywords": "Шаг 2/6 — Слова для исключения\nТекущие: {current}\nОтправьте список через запятую.",
    "skills": "Шаг 3/6 — Навыки\nТекущие: {current}\nОтправьте список через запятую.",
    "locations": "Шаг 4/6 — Локации\nТекущие: {current}\nОтправьте список через запятую.",
    "work_formats": "Шаг 5/6 — Формат работы\nВыберите один или несколько (нажмите Готово, чтобы продолжить).",
    "seniority_levels": "Шаг 6/6 — Уровень\nВыберите один или несколько (нажмите Готово, чтобы сохранить).",
}
OFF_TOPIC_REMINDER = "Вы в мастере настройки. /cancel для выхода."
SUMMARY_HEADER = "✅ Настройки сохранены"
PENDING_LINE_TEMPLATE = "✅ {n} вакансий уже ждут вас"
WIZARD_FIELDS = (
    "include_keywords",
    "exclude_keywords",
    "skills",
    "locations",
    "work_formats",
    "seniority_levels",
)
DONE_BUTTON_LABEL = "Готово"

wizard_router = Router()


def _parse_csv(text: str) -> list[str]:
    return [s.strip() for s in (text or "").split(",") if s.strip()]


def _build_toggle_keyboard(options: tuple[str, ...], selected: list[str]) -> InlineKeyboardMarkup:
    rows = []
    for opt in options:
        label = f"✓ {opt}" if opt in selected else opt
        rows.append([InlineKeyboardButton(text=label, callback_data=f"{TOGGLE_PREFIX}{opt}")])
    rows.append([InlineKeyboardButton(text=DONE_BUTTON_LABEL, callback_data=DONE_CALLBACK)])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _format_list(values: list[str]) -> str:
    return ", ".join(values) if values else "—"


async def _load_or_create_subscription(db, user_id: int) -> Subscription:
    existing = await db.execute(select(Subscription).where(Subscription.user_id == user_id))
    subscription = existing.scalar_one_or_none()
    if subscription is None:
        subscription = Subscription(user_id=user_id, profile_name=DEFAULT_PROFILE_NAME)
        db.add(subscription)
        await db.flush()
    return subscription


@wizard_router.message(Command("settings"))
async def cmd_settings_entry(message: Message, state: FSMContext):
    if message.from_user is None:
        return
    async with async_session_factory() as db:
        existing = await db.execute(select(User).where(User.telegram_user_id == message.from_user.id))
        user = existing.scalar_one_or_none()
        if user is None:
            await message.answer(NOT_STARTED_TEXT)
            return
        subscription = await _load_or_create_subscription(db, user.id)
        await db.commit()
        data = {
            "include_keywords": list(subscription.include_keywords or []),
            "exclude_keywords": list(subscription.exclude_keywords or []),
            "skills": list(subscription.skills or []),
            "locations": list(subscription.locations or []),
            "work_formats": list(subscription.work_formats or []),
            "seniority_levels": list(subscription.seniority_levels or []),
        }
    await state.set_data(data)
    await state.set_state(SettingsWizard.include_keywords)
    await message.answer(STEP_PROMPTS["include_keywords"].format(current=_format_list(data["include_keywords"])))


@wizard_router.message(StateFilter(SettingsWizard.include_keywords), F.text & ~F.text.startswith("/"))
async def step_include_keywords(message: Message, state: FSMContext):
    await state.update_data(include_keywords=_parse_csv(message.text or ""))
    await state.set_state(SettingsWizard.exclude_keywords)
    data = await state.get_data()
    await message.answer(STEP_PROMPTS["exclude_keywords"].format(current=_format_list(data.get("exclude_keywords", []))))


@wizard_router.message(StateFilter(SettingsWizard.exclude_keywords), F.text & ~F.text.startswith("/"))
async def step_exclude_keywords(message: Message, state: FSMContext):
    await state.update_data(exclude_keywords=_parse_csv(message.text or ""))
    await state.set_state(SettingsWizard.skills)
    data = await state.get_data()
    await message.answer(STEP_PROMPTS["skills"].format(current=_format_list(data.get("skills", []))))


@wizard_router.message(StateFilter(SettingsWizard.skills), F.text & ~F.text.startswith("/"))
async def step_skills(message: Message, state: FSMContext):
    await state.update_data(skills=_parse_csv(message.text or ""))
    await state.set_state(SettingsWizard.locations)
    data = await state.get_data()
    await message.answer(STEP_PROMPTS["locations"].format(current=_format_list(data.get("locations", []))))


@wizard_router.message(StateFilter(SettingsWizard.locations), F.text & ~F.text.startswith("/"))
async def step_locations(message: Message, state: FSMContext):
    await state.update_data(locations=_parse_csv(message.text or ""))
    await state.set_state(SettingsWizard.work_formats)
    data = await state.get_data()
    await message.answer(
        STEP_PROMPTS["work_formats"],
        reply_markup=_build_toggle_keyboard(WORK_FORMAT_CHOICES, data.get("work_formats", [])),
    )


@wizard_router.callback_query(StateFilter(SettingsWizard.work_formats), F.data.startswith(TOGGLE_PREFIX))
async def toggle_work_formats(call: CallbackQuery, state: FSMContext):
    await call.answer()
    value = (call.data or "")[len(TOGGLE_PREFIX) :]
    data = await state.get_data()
    selected = list(data.get("work_formats", []))
    if value == "done":
        await state.update_data(work_formats=selected)
        await state.set_state(SettingsWizard.seniority_levels)
        await call.message.answer(
            STEP_PROMPTS["seniority_levels"],
            reply_markup=_build_toggle_keyboard(SENIORITY_CHOICES, data.get("seniority_levels", [])),
        )
        return
    if value not in WORK_FORMAT_CHOICES:
        return
    if value in selected:
        selected.remove(value)
    else:
        selected.append(value)
    await state.update_data(work_formats=selected)
    try:
        await call.message.edit_reply_markup(reply_markup=_build_toggle_keyboard(WORK_FORMAT_CHOICES, selected))
    except TelegramBadRequest:
        pass


@wizard_router.callback_query(StateFilter(SettingsWizard.seniority_levels), F.data.startswith(TOGGLE_PREFIX))
async def toggle_seniority_levels(call: CallbackQuery, state: FSMContext):
    await call.answer()
    value = (call.data or "")[len(TOGGLE_PREFIX) :]
    data = await state.get_data()
    selected = list(data.get("seniority_levels", []))
    if value == "done":
        await state.update_data(seniority_levels=selected)
        final_data = await state.get_data()
        if call.from_user is None:
            await state.clear()
            return
        async with async_session_factory() as db:
            existing = await db.execute(select(User).where(User.telegram_user_id == call.from_user.id))
            user = existing.scalar_one_or_none()
            if user is None:
                await state.clear()
                await call.message.answer(NOT_STARTED_TEXT)
                return
            subscription = await _load_or_create_subscription(db, user.id)
            for field in WIZARD_FIELDS:
                setattr(subscription, field, list(final_data.get(field, [])))
            pending_n = (
                await db.execute(
                    select(func.count(DeliveryQueue.id)).where(
                        DeliveryQueue.user_id == user.id,
                        DeliveryQueue.status == "pending",
                    )
                )
            ).scalar_one()
            await db.commit()

        await state.clear()
        lines = [SUMMARY_HEADER]
        labels = {
            "include_keywords": "Включать",
            "exclude_keywords": "Исключать",
            "skills": "Навыки",
            "locations": "Локации",
            "work_formats": "Формат",
            "seniority_levels": "Уровень",
        }
        for field in WIZARD_FIELDS:
            lines.append(f"{labels[field]}: {_format_list(final_data.get(field, []))}")
        if pending_n > 0:
            lines.append(PENDING_LINE_TEMPLATE.format(n=pending_n))
        await call.message.answer("\n".join(lines))
        return
    if value not in SENIORITY_CHOICES:
        return
    if value in selected:
        selected.remove(value)
    else:
        selected.append(value)
    await state.update_data(seniority_levels=selected)
    try:
        await call.message.edit_reply_markup(reply_markup=_build_toggle_keyboard(SENIORITY_CHOICES, selected))
    except TelegramBadRequest:
        pass


@wizard_router.message(StateFilter(SettingsWizard))
async def wizard_off_topic(message: Message, state: FSMContext):
    current = await state.get_state()
    name = current.split(":")[-1] if current else "include_keywords"
    data = await state.get_data()
    if name in ("work_formats", "seniority_levels"):
        choices = WORK_FORMAT_CHOICES if name == "work_formats" else SENIORITY_CHOICES
        await message.answer(
            f"{OFF_TOPIC_REMINDER}\n{STEP_PROMPTS[name]}",
            reply_markup=_build_toggle_keyboard(choices, data.get(name, [])),
        )
    else:
        await message.answer(
            f"{OFF_TOPIC_REMINDER}\n"
            f"{STEP_PROMPTS[name].format(current=_format_list(data.get(name, [])))}"
        )
