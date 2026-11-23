"""Constants for the Pronote integration."""

from homeassistant.const import Platform

DOMAIN = "pronote"
EVENT_TYPE = "pronote_event"

LESSON_MAX_DAYS = 15
LESSON_NEXT_DAY_SEARCH_LIMIT = 30
HOMEWORK_MAX_DAYS = 15

GRADES_TO_DISPLAY = 11
EVALUATIONS_TO_DISPLAY = 15

INFO_SURVEY_LIMIT_MAX_DAYS = 7

HOMEWORK_DESC_MAX_LENGTH = 125

# Cap on the discussions exposed as an attribute (HA attribute size limit)
DISCUSSIONS_LIMIT = 50
# Pronote tab of the discussions (some schools close it to parents)
DISCUSSIONS_TAB = 131

# default values for options
DEFAULT_REFRESH_INTERVAL = 15
DEFAULT_ALARM_OFFSET = 60
UPDATE_TIMEOUT = 300
DEFAULT_LUNCH_BREAK_TIME = "13:00"
# "auto" keeps the period PRONOTE reports as current; a school can declare
# trimestres and semestres at once while grading only one of them
PERIOD_TYPES = ["auto", "trimestre", "semestre", "mi-semestre"]
DEFAULT_PERIOD_TYPE = "auto"

PLATFORMS = [Platform.SENSOR, Platform.CALENDAR]
