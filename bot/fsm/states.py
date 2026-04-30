from aiogram.fsm.state import State, StatesGroup


class SettingsWizard(StatesGroup):
    include_keywords = State()
    exclude_keywords = State()
    skills = State()
    locations = State()
    work_formats = State()
    seniority_levels = State()
