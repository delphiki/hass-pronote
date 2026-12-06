from homeassistant.core import HomeAssistant, callback
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers import entity_registry as er
from homeassistant.util import slugify as ha_slugify
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorStateClass,
    SensorEntity,
)

from homeassistant.helpers.update_coordinator import (
    CoordinatorEntity,
)

from datetime import datetime

from .coordinator import PronoteDataUpdateCoordinator
from .pronote_formatter import *
from .server_status import PronoteServerStatusSensor, get_pronote_base_url

from .const import (
    DOMAIN,
    PERIOD_TYPE_CHANGED,
    GRADES_TO_DISPLAY,
    EVALUATIONS_TO_DISPLAY,
    DEFAULT_LUNCH_BREAK_TIME,
)


def len_or_none(data):
    return None if data is None else len(data)


async def async_setup_entry(
        hass: HomeAssistant,
        config_entry: ConfigEntry,
        async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator: PronoteDataUpdateCoordinator = hass.data[DOMAIN][
        config_entry.entry_id
    ]["coordinator"]

    # Server status sensor: independent of the coordinator data, so it is
    # created (and keeps probing) even when Pronote is unreachable — which is
    # precisely the situation it exists to report.
    base_url = get_pronote_base_url(config_entry.data)
    if base_url is not None:
        async_add_entities([PronoteServerStatusSensor(config_entry, base_url)])

    # Pronote may be unreachable (e.g. at startup during an outage): the
    # coordinator then has no data yet, so create no data entities. The entry is
    # reloaded once data becomes available (see __init__.py), which re-runs this
    # setup with real data.
    if coordinator.data is None or coordinator.data.get("current_period") is None:
        return

    current_period_key = slugify(coordinator.data["current_period"].name, separator="_")

    sensors = [
        PronoteClassSensor(coordinator),
        PronoteVersionSensor(coordinator),
        PronoteTimetableSensor(
            coordinator, key="lessons_today", name="Today's timetable",
            translation_key="lessons_today",
        ),
        PronoteTimetableSensor(
            coordinator, key="lessons_tomorrow", name="Tomorrow's timetable",
            translation_key="lessons_tomorrow",
        ),
        PronoteTimetableSensor(
            coordinator, key="lessons_next_day", name="Next day's timetable",
            translation_key="lessons_next_day",
        ),
        PronoteTimetableSensor(
            coordinator, key="lessons_period", name="Period's timetable",
            translation_key="lessons_period",
        ),
        PronoteHomeworkSensor(
            coordinator, key="homework", name="Homework",
            translation_key="homework",
        ),
        PronoteHomeworkSensor(
            coordinator, key="homework_period", name="Period's homework",
            translation_key="homework_period",
        ),
        # period related sensors
        PronoteGradesSensor(
            coordinator, key="grades", name="Grades", period_key=current_period_key,
            translation_key="grades",
        ),
        PronoteAbsensesSensor(
            coordinator, key="absences", name="Absences", period_key=current_period_key,
            translation_key="absences",
        ),
        PronoteEvaluationsSensor(
            coordinator,
            key="evaluations",
            name="Evaluations",
            period_key=current_period_key,
            translation_key="evaluations",
        ),
        PronoteAveragesSensor(
            coordinator, key="averages", name="Averages", period_key=current_period_key,
            translation_key="averages",
        ),
        PronotePunishmentsSensor(
            coordinator,
            key="punishments",
            name="Punishments",
            period_key=current_period_key,
            translation_key="punishments",
        ),
        PronoteDelaysSensor(
            coordinator, key="delays", name="Delays", period_key=current_period_key,
            translation_key="delays",
        ),
        # generic sensors
        PronoteInformationAndSurveysSensor(coordinator),
        PronoteDiscussionsSensor(coordinator),
        PronoteGenericSensor(
            coordinator, "ical_url", "Timetable iCal URL",
            translation_key="ical_url",
        ),
        PronoteGenericSensor(
            coordinator,
            coordinator_key="next_alarm",
            name="Next alarm",
            device_class=SensorDeviceClass.TIMESTAMP,
            translation_key="next_alarm",
        ),
        PronoteMenusSensor(coordinator),
        PronoteOverallAverageSensor(
            coordinator,
            key="overall_average",
            name="Overall average",
            state=coordinator.data["overall_average"],
            period_key=current_period_key,
            translation_key="overall_average",
        ),
        # periods sensors
        PronoteCurrentPeriodSensor(coordinator),
        PronotePeriodsSensor(
            coordinator, key="periods", name="Periods",
            translation_key="periods",
        ),
        PronotePeriodsSensor(
            coordinator, key="previous_periods", name="previous Periods",
            translation_key="previous_periods",
        ),
        PronotePeriodsSensor(
            coordinator, key="active_periods", name="Active periods",
            translation_key="active_periods",
        ),
    ]

    for period in coordinator.data["previous_periods"]:
        period_key = slugify(period.name, separator="_")
        placeholders = {"period": period.name}
        sensors.extend(
            [
                PronoteGradesSensor(
                    coordinator,
                    key=f"grades_{period_key}",
                    name=f"Grades {period.name}",
                    period_key=period_key,
                    translation_key="grades_period",
                    translation_placeholders=placeholders,
                ),
                PronoteAveragesSensor(
                    coordinator,
                    key=f"averages_{period_key}",
                    name=f"Averages {period.name}",
                    period_key=period_key,
                    translation_key="averages_period",
                    translation_placeholders=placeholders,
                ),
                PronoteAbsensesSensor(
                    coordinator,
                    key=f"absences_{period_key}",
                    name=f"Absences {period.name}",
                    period_key=period_key,
                    translation_key="absences_period",
                    translation_placeholders=placeholders,
                ),
                PronoteDelaysSensor(
                    coordinator,
                    key=f"delays_{period_key}",
                    name=f"Delays {period.name}",
                    period_key=period_key,
                    translation_key="delays_period",
                    translation_placeholders=placeholders,
                ),
                PronoteEvaluationsSensor(
                    coordinator,
                    key=f"evaluations_{period_key}",
                    name=f"Evaluations {period.name}",
                    period_key=period_key,
                    translation_key="evaluations_period",
                    translation_placeholders=placeholders,
                ),
                PronotePunishmentsSensor(
                    coordinator,
                    key=f"punishments_{period_key}",
                    name=f"Punishments {period.name}",
                    period_key=period_key,
                    translation_key="punishments_period",
                    translation_placeholders=placeholders,
                ),
                PronoteOverallAverageSensor(
                    coordinator,
                    key=f"overall_average_{period_key}",
                    name=f"Overall average {period.name}",
                    state=coordinator.data[f"overall_average_{period_key}"],
                    period_key=period_key,
                    translation_key="overall_average_period",
                    translation_placeholders=placeholders,
                ),
            ]
        )

    if config_entry.entry_id in hass.data.get(PERIOD_TYPE_CHANGED, set()):
        hass.data[PERIOD_TYPE_CHANGED].discard(config_entry.entry_id)
        _remove_stale_period_sensors(hass, config_entry, coordinator, sensors)

    async_add_entities(sensors, False)

    known_period_keys = {
        slugify(p.name, separator="_") for p in coordinator.data["previous_periods"]
    }

    @callback
    def _reload_on_new_period() -> None:
        # needed so new (tri|se)mestre show up without a restart of HA
        current = {
            slugify(p.name, separator="_")
            for p in (coordinator.data or {}).get("previous_periods", [])
        }
        if current - known_period_keys:
            hass.config_entries.async_schedule_reload(config_entry.entry_id)

    config_entry.async_on_unload(coordinator.async_add_listener(_reload_on_new_period))


# Sensors created for each previous period, named "<kind> <period name>"
PERIOD_SENSOR_KINDS = (
    "Grades",
    "Averages",
    "Absences",
    "Delays",
    "Evaluations",
    "Punishments",
    "Overall average",
)


@callback
def _remove_stale_period_sensors(hass, config_entry, coordinator, sensors) -> None:
    """Remove the previous-period sensors the new period type no longer creates.

    The ones still created keep their registry entry, with the user's customizations.
    """
    prefix = f"{DOMAIN}_{coordinator.data['sensor_prefix']}_"
    kept = {sensor.unique_id for sensor in sensors}
    registry = er.async_get(hass)
    for entity in er.async_entries_for_config_entry(registry, config_entry.entry_id):
        if (
            entity.domain == "sensor"
            and entity.unique_id not in kept
            and any(
                entity.unique_id.startswith(f"{prefix}{kind} ")
                for kind in PERIOD_SENSOR_KINDS
            )
        ):
            registry.async_remove(entity.entity_id)


class PronoteGenericSensor(CoordinatorEntity, SensorEntity):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator,
            coordinator_key: str,
            name: str,
            state: str = None,
            device_class: str = None,
            *,
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(coordinator)
        self._coordinator_key = coordinator_key
        self._name = name
        self._state = state

        self._attr_has_entity_name = True
        if translation_key is not None:
            self._attr_translation_key = translation_key
            if translation_placeholders is not None:
                self._attr_translation_placeholders = translation_placeholders
        else:
            self._attr_name = self._name

        self._attr_device_info = DeviceInfo(
            name=f"Pronote - {self.coordinator.data['child_info'].name}",
            identifiers={(DOMAIN, self.coordinator.data["child_info"].name)},
            manufacturer="Pronote",
            model=self.coordinator.data["child_info"].name,
        )

        self._attr_unique_id = (
            f"{DOMAIN}_{self.coordinator.data['sensor_prefix']}_{self._name}"
        )
        # Pin entity_id to the English slug so it stays stable regardless of the
        # localized (translated) entity name.
        child_name = self.coordinator.data["child_info"].name
        self.entity_id = f"sensor.{ha_slugify(f'Pronote - {child_name} {self._name}')}"

        if device_class is not None:
            self._attr_device_class = device_class

        self._account_type = coordinator.data["account_type"]

    @property
    def native_value(self):
        """Return the state of the sensor."""
        value = self.coordinator.data[self._coordinator_key]
        if value is None:
            # a sensor with a numeric state_class can't carry the "unavailable" string
            return None if self.state_class else "unavailable"
        # Computed from the current data, _state was set once at setup
        if isinstance(value, (list, tuple, dict)):
            return len(value)
        if isinstance(value, (str, int, float, datetime)):
            return value
        return self._state

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        return {
            "full_name": self.coordinator.data["child_info"].name,
            "nickname": self.coordinator.config_entry.options.get("nickname"),
            "via_parent_account": self._account_type == "parent",
            "updated_at": self.coordinator.last_update_success_time,
        }

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return (
                self.coordinator.last_update_success
                # a period sensor's key is gone when its period is no longer returned
                and self.coordinator.data.get(self._coordinator_key) is not None
        )


class PronotePeriodRelatedSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator,
            key: str,
            name: str,
            state: str,
            period_key: str,
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            state,
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._period_key = period_key
        # Current period sensors (no period suffix) follow the period changes
        self._follows_current_period = not key.endswith(f"_{period_key}")

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        current_period = self.coordinator.data["current_period"]
        current_period_key = (
            slugify(current_period.name, separator="_") if current_period else None
        )
        period_key = current_period_key if self._follows_current_period else self._period_key
        attributes["period_key"] = period_key
        attributes["is_current_period"] = period_key == current_period_key

        return attributes


class PronoteOverallAverageSensor(PronotePeriodRelatedSensor):
    _attr_state_class = SensorStateClass.MEASUREMENT


class PronoteClassSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    def __init__(self, coordinator) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            "child_info",
            "Class",
            coordinator.data["child_info"].class_name,
            translation_key="class",
        )

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        return super().extra_state_attributes | {
            "class_name": self.coordinator.data["child_info"].class_name,
            "establishment": self.coordinator.data["child_info"].establishment,
        }


class PronoteVersionSensor(PronoteGenericSensor):
    """Version of the Pronote instance of the establishment."""

    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, coordinator) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            "pronote_version",
            "Pronote version",
            translation_key="pronote_version",
        )


class PronoteTimetableSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    # Recorder is limited to 16KB, period's lessons will exceed that
    _unrecorded_attributes = frozenset({"lessons"})

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str,
            name: str,
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key
        self._start_at = None
        self._end_at = None
        self._lunch_break_start_at = None
        self._lunch_break_end_at = None

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        lessons = self.coordinator.data[self._key]
        attributes = []
        canceled_counter = None
        single_day = self._key in [
            "lessons_today",
            "lessons_tomorrow",
            "lessons_next_day",
        ]
        try:
            lunch_break_time = datetime.strptime(
                self.coordinator.config_entry.options.get(
                    "lunch_break_time", DEFAULT_LUNCH_BREAK_TIME
                ),
                "%H:%M",
            ).time()
        except ValueError:
            lunch_break_time = datetime.strptime(DEFAULT_LUNCH_BREAK_TIME, "%H:%M").time()

        if lessons is not None:
            self._start_at = None
            self._end_at = None
            self._lunch_break_start_at = None
            self._lunch_break_end_at = None
            canceled_counter = 0
            for index, lesson in enumerate(lessons):
                if index == 0 or not (
                        lesson.start == lessons[index - 1].start and lesson.canceled is True
                ):
                    attributes.append(format_lesson(lesson, lunch_break_time))
                if lesson.canceled is False and self._start_at is None:
                    self._start_at = lesson.start
                if lesson.canceled is True:
                    canceled_counter += 1
                if single_day is True and lesson.canceled is False:
                    self._end_at = lesson.end
                    if lesson.end.time() < lunch_break_time:
                        self._lunch_break_start_at = lesson.end
                    if (
                            self._lunch_break_end_at is None
                            and lesson.start.time() >= lunch_break_time
                    ):
                        self._lunch_break_end_at = lesson.start

        result = super().extra_state_attributes | {
            "updated_at": self.coordinator.last_update_success_time,
            "lessons": attributes,
            "canceled_lessons_counter": canceled_counter,
            "day_start_at": self._start_at,
            "day_end_at": self._end_at,
        }

        if single_day is True:
            result["lunch_break_start_at"] = self._lunch_break_start_at
            result["lunch_break_end_at"] = self._lunch_break_end_at

        return result


class PronoteGradesSensor(PronotePeriodRelatedSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str = "grades",
            name: str = "Grades",
            period_key: str = "current",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            period_key,
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        grades = []
        index_note = 0
        if self.coordinator.data[self._key] is not None:
            for grade in self.coordinator.data[self._key]:
                if index_note == GRADES_TO_DISPLAY:
                    break
                index_note += 1
                grades.append(format_grade(grade))

        attributes["grades"] = grades

        return attributes


class PronoteHomeworkSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str = "homework",
            name: str = "Homework",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        homework_attributes = []
        todo_counter = None
        if self.coordinator.data[self._key] is not None:
            todo_counter = 0
            for homework in self.coordinator.data[self._key]:
                homework_attributes.append(homework)
                if homework["done"] is False:
                    todo_counter += 1

        attributes["homework"] = homework_attributes
        attributes["todo_counter"] = todo_counter

        return attributes


class PronoteAbsensesSensor(PronotePeriodRelatedSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str = "absences",
            name: str = "Absences",
            period_key: str = "current",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            period_key,
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        absences = []
        if self.coordinator.data[self._key] is not None:
            for absence in self.coordinator.data[self._key]:
                absences.append(format_absence(absence))

        attributes["absences"] = absences

        return attributes


class PronoteDelaysSensor(PronotePeriodRelatedSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str = "delays",
            name: str = "Delays",
            period_key: str = "current",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            period_key,
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        delays = []
        if self.coordinator.data[self._key] is not None:
            for delay in self.coordinator.data[self._key]:
                delays.append(format_delay(delay))

        attributes["delays"] = delays

        return attributes


class PronoteEvaluationsSensor(PronotePeriodRelatedSensor):
    """Representation of a Pronote sensor."""

    # Recorder is limited to 16KB, evaluations and their acquisitions exceed that
    _unrecorded_attributes = frozenset({"evaluations"})

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str = "evaluations",
            name: str = "Evaluations",
            period_key: str = "current",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            period_key,
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        evaluations = []
        index_note = 0
        if self.coordinator.data[self._key] is not None:
            for evaluation in self.coordinator.data[self._key]:
                if index_note == EVALUATIONS_TO_DISPLAY:
                    break
                index_note += 1
                evaluations.append(format_evaluation(evaluation))

        attributes["evaluations"] = evaluations

        return attributes


class PronoteAveragesSensor(PronotePeriodRelatedSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str = "averages",
            name: str = "Averages",
            period_key: str = "current",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            period_key,
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        averages = []
        if self.coordinator.data[self._key] is not None:
            for average in self.coordinator.data[self._key]:
                averages.append(format_average(average))

        attributes["averages"] = sorted(averages, key=lambda a: a["subject"])

        return attributes


class PronotePunishmentsSensor(PronotePeriodRelatedSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator: PronoteDataUpdateCoordinator,
            key: str = "punishments",
            name: str = "Punishments",
            period_key: str = "current",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            period_key,
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        punishments = []
        if self.coordinator.data[self._key] is not None:
            for punishment in self.coordinator.data[self._key]:
                punishments.append(format_punishment(punishment))

        attributes["punishments"] = punishments

        return attributes


class PronoteMenusSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    def __init__(self, coordinator) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            "menus",
            "Menus",
            len_or_none(coordinator.data["menus"]),
            translation_key="menus",
        )

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        menus = []
        if self.coordinator.data["menus"] is not None:
            for menu in self.coordinator.data["menus"]:
                menus.append(format_menu(menu))

        attributes["menus"] = menus

        return attributes


class PronoteInformationAndSurveysSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    def __init__(self, coordinator) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            "information_and_surveys",
            "Information and surveys",
            len_or_none(coordinator.data["information_and_surveys"]),
            translation_key="information_and_surveys",
        )

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        information_and_surveys = []
        unread_count = None
        if not self.coordinator.data["information_and_surveys"] is None:
            unread_count = 0
            for information_and_survey in self.coordinator.data[
                "information_and_surveys"
            ]:
                formatted = format_information_and_survey(information_and_survey)
                confirmed = (
                    self.coordinator.data.get("information_acknowledgments") or {}
                ).get(formatted["key"])
                formatted["acknowledged"] = confirmed is not None
                formatted["acknowledged_at"] = confirmed
                information_and_surveys.append(formatted)
                if information_and_survey.read is False:
                    unread_count += 1

        attributes["unread_count"] = unread_count
        attributes["information_and_surveys"] = information_and_surveys

        return attributes


class PronoteDiscussionsSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    # Message contents would fill the database at every refresh
    _unrecorded_attributes = frozenset({"discussions"})

    def __init__(self, coordinator) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            "discussions",
            "Discussions",
            len_or_none(coordinator.data["discussions"]),
            translation_key="discussions",
        )

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        discussions = []
        unread_count = None
        if not self.coordinator.data["discussions"] is None:
            unread_count = 0
            unread_messages = self.coordinator.data["unread_messages"] or []
            for discussion in self.coordinator.data["discussions"]:
                formatted = format_discussion(discussion)
                formatted["unread_messages"] = [
                    message
                    for message in unread_messages
                    if (message["subject"], message["creator"])
                    == (discussion.subject, discussion.creator)
                ]
                discussions.append(formatted)
                unread_count += discussion.unread

        attributes["unread_count"] = unread_count
        attributes["discussions"] = discussions

        return attributes


class PronoteCurrentPeriodSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    def __init__(self, coordinator) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            "current_period",
            "Current period",
            translation_key="current_period",
        )

    @property
    def native_value(self):
        period = self.coordinator.data["current_period"]
        return period.name if period is not None else "unavailable"

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        period = self.coordinator.data["current_period"]
        attributes = super().extra_state_attributes

        return attributes | format_period(period, True)


class PronotePeriodsSensor(PronoteGenericSensor):
    """Representation of a Pronote sensor."""

    def __init__(
            self,
            coordinator,
            key: str = "periods",
            name: str = "periods",
            translation_key: str = None,
            translation_placeholders: dict = None,
    ) -> None:
        """Initialize the Pronote sensor."""
        super().__init__(
            coordinator,
            key,
            name,
            len_or_none(coordinator.data[key]),
            translation_key=translation_key,
            translation_placeholders=translation_placeholders,
        )
        self._key = key

    @property
    def extra_state_attributes(self):
        """Return the state attributes."""
        attributes = super().extra_state_attributes
        periods = []
        current_period = self.coordinator.data["current_period"]
        current_period_name = current_period.name if current_period else None
        if not self.coordinator.data[self._key] is None:
            for period in self.coordinator.data[self._key]:
                periods.append(
                    format_period(period, period.name == current_period_name)
                )

        attributes["periods"] = periods

        return attributes
