from datetime import datetime
from homeassistant.core import HomeAssistant, callback
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.util import dt as dt_util, slugify
from homeassistant.util.dt import get_time_zone
from zoneinfo import ZoneInfo

from homeassistant.helpers.update_coordinator import CoordinatorEntity
from .coordinator import PronoteDataUpdateCoordinator
from .pronote_formatter import format_displayed_lesson

from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Pronote calendar based on a config entry."""
    coordinator: PronoteDataUpdateCoordinator = hass.data[DOMAIN][
        config_entry.entry_id
    ]["coordinator"]

    if coordinator.data is None or coordinator.data.get("child_info") is None:
        return

    async_add_entities([PronoteCalendar(coordinator, config_entry)], False)


@callback
def async_get_calendar_event_from_lessons(
    lesson, timezone, uid_prefix
) -> CalendarEvent:
    """Get a HASS CalendarEvent from a Pronote Lesson."""
    tz = ZoneInfo(timezone)

    lesson_name = format_displayed_lesson(lesson)
    if lesson.canceled:
        lesson_name = f"Annulé - {lesson_name}"

    return CalendarEvent(
        summary=lesson_name,
        description=f"{lesson.teacher_name} - Salle {lesson.classroom}",
        location=f"Salle {lesson.classroom}",
        start=lesson.start.replace(tzinfo=tz),
        end=lesson.end.replace(tzinfo=tz),
        # lesson.id changes at each login, start + num is stable
        uid=f"{uid_prefix}-{lesson.start:%Y%m%dT%H%M}-{lesson.num}",
    )


class PronoteCalendar(CoordinatorEntity, CalendarEntity):

    def __init__(
        self,
        coordinator: PronoteDataUpdateCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialize the ReCollect Waste entity."""
        super().__init__(coordinator, entry)

        child_name = coordinator.data["child_info"].name

        # The device name ("Pronote - <child>") already identifies the child,
        # so the entity name is just the translated "Timetable".
        self._attr_has_entity_name = True
        self._attr_translation_key = "timetable"
        self._attr_unique_id = f"{coordinator.data['sensor_prefix']}-timetable"
        # Pin the entity_id to the one generated before has_entity_name was
        # enabled, so new installs keep calendar.pronote_<child>.
        self.entity_id = f"calendar.{slugify(f'Pronote - {child_name}')}"
        self._attr_device_info = DeviceInfo(
            name=f"Pronote - {self.coordinator.data['child_info'].name}",
            identifiers={(DOMAIN, self.coordinator.data["child_info"].name)},
            manufacturer="Pronote",
            model=self.coordinator.data["child_info"].name,
        )

    @property
    def event(self) -> CalendarEvent | None:
        """Return the lesson in progress, else the next one."""
        # Not cached: when HA rewrites the state at the end of a lesson, this
        # moves on to the next one without waiting for a refresh
        now = dt_util.now().replace(tzinfo=None)
        lesson = min(
            (
                lesson
                for lesson in self.coordinator.data.get("lessons_period") or []
                if not lesson.canceled and now < lesson.end
            ),
            key=lambda lesson: lesson.start,
            default=None,
        )
        if lesson is None:
            return None
        return async_get_calendar_event_from_lessons(
            lesson, self.hass.config.time_zone, self.unique_id
        )

    async def async_get_events(
        self,
        hass: HomeAssistant,
        start_date: datetime,
        end_date: datetime,
    ) -> list[CalendarEvent]:
        """Return calendar events within a datetime range."""
        tz = ZoneInfo(hass.config.time_zone)
        start = start_date.astimezone(tz).replace(tzinfo=None)
        end = end_date.astimezone(tz).replace(tzinfo=None)
        return [
            async_get_calendar_event_from_lessons(
                event, hass.config.time_zone, self.unique_id
            )
            for event in self.coordinator.data["lessons_period"] or []
            if event.canceled == False and event.start < end and event.end > start
        ]
