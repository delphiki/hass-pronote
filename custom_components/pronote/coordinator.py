"""Data update coordinator for the Pronote integration."""

from __future__ import annotations

import asyncio
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import logging
from pronotepy.dataClasses import Average as PronoteAverage
from pronotepy.dataClasses import Period as PronotePeriod
from pronotepy.dataClasses import Util as PronoteUtil
from pronotepy.exceptions import ParsingError
from .pronote_helper import *
from .pronote_formatter import *
import re
from zoneinfo import ZoneInfo
from slugify import slugify

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import (
    TimestampDataUpdateCoordinator,
    UpdateFailed,
)


from .const import (
    LESSON_MAX_DAYS,
    LESSON_NEXT_DAY_SEARCH_LIMIT,
    HOMEWORK_MAX_DAYS,
    ICAL_MAX_FAILURES,
    ICAL_TAB,
    INFO_SURVEY_LIMIT_MAX_DAYS,
    DISCUSSIONS_LIMIT,
    DISCUSSIONS_TAB,
    DEFAULT_DISCUSSIONS_ENABLED,
    EVENT_TYPE,
    DEFAULT_REFRESH_INTERVAL,
    DEFAULT_ALARM_OFFSET,
    DEFAULT_PERIOD_TYPE,
    UPDATE_TIMEOUT,
)

_LOGGER = logging.getLogger(__name__)


def get_current_period(client, period_type=DEFAULT_PERIOD_TYPE):
    """Current period, falling back on client.periods for parent accounts."""
    if period_type == DEFAULT_PERIOD_TYPE:
        try:
            return client.current_period
        except Exception as ex:
            _LOGGER.info("Error getting current period from pronote: %s", ex)
        period_types = ("trimestre", "semestre")
    else:
        period_types = (period_type,)
    today = date.today()
    try:
        periods = [p for p in client.periods if p.start.date() <= today <= p.end.date()]
    except Exception as ex:
        _LOGGER.info("Error getting periods from pronote: %s", ex)
        return None
    for kind in period_types:
        for period in periods:
            if period.name.lower().startswith(kind):
                return period
    if period_type != DEFAULT_PERIOD_TYPE:
        # a school may not declare the next one yet: stay on the last ended one
        ended = [
            p for p in client.periods
            if p.name.lower().startswith(period_type) and p.end.date() < today
        ]
        if ended:
            return max(ended, key=lambda p: p.end)
    return periods[0] if periods else None


def get_grades(period):
    if period is None:
        return None
    try:
        grades = period.grades
        return sorted(grades, key=lambda grade: grade.date, reverse=True)
    except Exception as ex:
        _LOGGER.info("Error getting grades from period (%s): %s", period.name, ex)
        return None


def get_absences(period):
    if period is None:
        return None
    try:
        absences = period.absences
        return sorted(absences, key=lambda absence: absence.from_date, reverse=True)
    except Exception as ex:
        _LOGGER.info("Error getting absences from period (%s): %s", period.name, ex)
        return None


def get_delays(period):
    if period is None:
        return None
    try:
        delays = period.delays
        return sorted(delays, key=lambda delay: delay.date, reverse=True)
    except Exception as ex:
        _LOGGER.info("Error getting delays from period (%s): %s", period.name, ex)
        return None


def get_averages(period):
    if period is None:
        return None
    try:
        response = period._client.post(
            "DernieresNotes", 198, {"Periode": {"N": period.id, "L": period.name}}
        )
        services = response["dataSec"]["data"]["listeServices"]["V"]
    except Exception as ex:
        _LOGGER.info("Error getting averages from period (%s): %s", period.name, ex)
        return None
    try:
        return [PronoteAverage(service) for service in services]
    except Exception:
        # some schools leave out the class average/min/max, or a subject has no average yet
        return _parse_averages_tolerant(services)


def _raw_value(item: dict, key: str):
    node = item.get(key)
    if not isinstance(node, dict):
        return None
    value = node.get("V")
    if isinstance(value, str) and "|" in value:
        # Pronote special grades ("|1" = Absent, ...): same translation as pronotepy
        try:
            return PronoteUtil.grade_parse(value)
        except Exception:
            return None
    return value


def _parse_averages_tolerant(services):
    averages = []
    for item in services:
        student = _raw_value(item, "moyEleve")
        out_of = _raw_value(item, "baremeMoyEleve")
        if student is None or out_of is None:
            # the averages card needs both
            continue
        averages.append(
            SimpleNamespace(
                student=student,
                class_average=_raw_value(item, "moyClasse"),
                max=_raw_value(item, "moyMax"),
                min=_raw_value(item, "moyMin"),
                out_of=out_of,
                default_out_of=_raw_value(item, "baremeMoyEleveParDefaut") or "",
                subject=SimpleNamespace(
                    id=item.get("N"), name=item.get("L"), groups=False
                ),
                background_color=(item.get("couleur") or None),
            )
        )
    # Same as before the fallback when nothing is published: empty sensor
    return averages or None


def get_punishments(period):
    if period is None:
        return None
    try:
        punishments = period.punishments
        return sorted(
            punishments,
            key=lambda punishment: punishment.given.strftime("%Y-%m-%d"),
            reverse=True,
        )
    except Exception as ex:
        _LOGGER.info("Error getting punishments from period (%s): %s", period.name, ex)
        return None


def get_evaluations(period):
    if period is None:
        return None
    try:
        evaluations = period.evaluations
        evaluations = sorted(evaluations, key=lambda evaluation: (evaluation.name))
        return sorted(
            evaluations, key=lambda evaluation: (evaluation.date), reverse=True
        )
    except Exception as ex:
        _LOGGER.info("Error getting evaluations from period (%s): %s", period.name, ex)
        return None


def get_overall_average(period):
    if period is None:
        return None
    try:
        overall_average = period.overall_average
    except Exception as ex:
        _LOGGER.info(
            "Error getting overall average from period (%s): %s", period.name, ex
        )
        return None
    # Pronote gives "17,87", and "-1" when there is no average
    try:
        overall_average = float(overall_average.replace(",", "."))
    except (AttributeError, ValueError):
        return None
    return None if overall_average == -1 else overall_average


class PronoteDataUpdateCoordinator(TimestampDataUpdateCoordinator):
    """Data update coordinator for the Pronote integration."""

    config_entry: ConfigEntry

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass=hass,
            logger=_LOGGER,
            name=entry.title,
            update_interval=timedelta(
                minutes=entry.options.get("refresh_interval", DEFAULT_REFRESH_INTERVAL)
            ),
        )
        self.config_entry = entry
        self._ical_failures = 0
        self._ical_retry_day = None
        self.pending_marks: list[dict] = []
        # Keys of the last information list loaded: a refresh empties self.data while it runs
        self._information_keys: set[str] = set()

    def queue_read_mark(self, key: str, read: bool, acknowledge: bool) -> bool:
        """Queue a read mark for the next refresh. False when the information is not in the last loaded list."""
        if key not in self._information_keys:
            return False
        others = [mark for mark in self.pending_marks if mark["key"] != key]
        self.pending_marks = others[-49:] + [{"key": key, "read": read, "acknowledge": acknowledge}]
        return True

    async def _async_update_data(self) -> dict[Platform, dict[str, Any]]:
        previous_data = None if self.data is None else self.data.copy()
        try:
            async with asyncio.timeout(UPDATE_TIMEOUT):
                return await self._async_update()
        except BaseException:
            # a timed out refresh is cancelled mid-way, keep the last data
            self.data = previous_data
            raise

    async def _async_update(self) -> dict[Platform, dict[str, Any]]:
        """Get the latest data from Pronote and updates the state."""
        today = date.today()
        previous_data = None if self.data is None else self.data.copy()

        config_data = self.config_entry.data
        self.data = {
            "account_type": config_data["account_type"],
            "sensor_prefix": None,
            "child_info": None,
            "lessons_today": [],
            "lessons_tomorrow": [],
            "lessons_next_day": [],
            "lessons_period": [],
            "ical_url": None,
            "grades": [],
            "averages": [],
            "homework": [],
            "homework_period": [],
            "absences": [],
            "delays": [],
            "evaluations": [],
            "punishments": [],
            "menus": [],
            "information_and_surveys": [],
            "information_acknowledgments": {},
            "discussions": [],
            "unread_messages": [],
            "periods": [],
            "current_period": None,
            "previous_periods": [],
            "active_periods": [],
            "next_alarm": None,
            "overall_average": None,
            "pronote_version": None,
        }

        # HA cancels async_add_executor_job futures at stop, but the login thread
        # keeps going and spends the token: keep the new one
        login = self.hass.loop.run_in_executor(None, get_pronote_client, config_data)
        try:
            client = await asyncio.shield(login)
        except asyncio.CancelledError:
            self.hass.async_create_task(self._save_late_login(login))
            raise
        except AUTH_ERRORS as err:
            # Stop polling and ask the user for new auth
            self.data = previous_data
            raise ConfigEntryAuthFailed(
                f"Pronote authentication failed: {err}"
            ) from err
        except Exception:
            self.data = previous_data
            raise
        if client is None:
            # Keep the last data for compare_data on the next update
            self.data = previous_data
            raise UpdateFailed("Unable to init pronote client")

        try:
            return await self._fetch_data(client, today, previous_data)
        except Exception:
            self.data = previous_data
            raise
        finally:
            # A refresh() during the update rotates the token again
            try:
                await self._save_credentials(client)
            except Exception as ex:
                _LOGGER.warning("Error saving pronote credentials: %s", ex)
            try:
                await self.hass.async_add_executor_job(client.communication.session.close)
            except Exception:
                pass
            # shared across children: only drop this client's periods (incl. ones replaced by a refresh())
            PronotePeriod.instances.difference_update(
                [
                    p
                    for p in list(PronotePeriod.instances)
                    # _strip_client_refs already cut the ones reached through the grades
                    if p._client is client or p._client is None
                ]
            )

    async def _save_late_login(self, login):
        """Save the token rotated by a login whose refresh was cancelled."""
        try:
            client = await login
            if client is not None:
                await self._save_credentials(client)
        except Exception as ex:
            _LOGGER.warning("Error saving pronote credentials: %s", ex)

    async def _save_credentials(self, client):
        new_creds = await self.hass.async_add_executor_job(client.export_credentials)
        new_data = self.config_entry.data.copy()
        new_data.update({k: v for k, v in new_creds.items() 
                         if k in ['jeton', 'uuid', 'client_identifier']})
        
        # + client.password (QR PIN ou jeton) 
        new_data["qr_code_password"] = client.password
        if new_creds.get("uuid"):
            new_data["qr_code_uuid"] = new_creds["uuid"]
        
        self.hass.config_entries.async_update_entry(self.config_entry, data=new_data)

    async def _fetch_data(self, client, today, previous_data):
        """Fetch all data from Pronote client."""
        config_data = self.config_entry.data

        # Save possibly refreshed credentials
        await self._save_credentials(client)

        child_info = client.info

        if config_data["account_type"] == "parent":
            client.set_child(config_data["child"])
            child_info = client._selected_child

        if child_info is None:
            return None

        self.data["child_info"] = child_info
        self.data["sensor_prefix"] = re.sub("[^A-Za-z]", "_", child_info.name.lower())

        # PRONOTE version of the establishment instance, exposed as a
        # diagnostic sensor. Read defensively: it is only there to help
        # troubleshooting, it must never break a refresh.
        self.data["pronote_version"] = (
            client.func_options.get("dataSec", {})
            .get("data", {})
            .get("General", {})
            .get("versionPN")
        )

        current_period = await self.hass.async_add_executor_job(
            get_current_period,
            client,
            self.config_entry.options.get("period_type", DEFAULT_PERIOD_TYPE),
        )

        # Lessons
        try:
            lessons_today = await self.hass.async_add_executor_job(
                client.lessons, today
            )
            self.data["lessons_today"] = sorted(
                lessons_today, key=lambda lesson: lesson.start
            )
        except Exception as ex:
            self.data["lessons_today"] = None
            _LOGGER.info("Error getting lessons_today from pronote: %s", ex)

        try:
            lessons_tomorrow = await self.hass.async_add_executor_job(
                client.lessons, today + timedelta(days=1)
            )
            self.data["lessons_tomorrow"] = sorted(
                lessons_tomorrow, key=lambda lesson: lesson.start
            )
        except Exception as ex:
            self.data["lessons_tomorrow"] = None
            _LOGGER.info("Error getting lessons_tomorrow from pronote: %s", ex)

        lessons_period = None
        delta = LESSON_MAX_DAYS
        while True and delta > 0:
            try:
                lessons_period = await self.hass.async_add_executor_job(
                    client.lessons, today, today + timedelta(days=delta)
                )
            except Exception as ex:
                _LOGGER.debug(
                    f"No lessons at: {delta} from today, searching best earlier alternative ({ex})"
                )
            if lessons_period:
                break
            delta = delta - 1
        _LOGGER.debug(
            f"Lessons found at: {delta} days, for a maximum of {LESSON_MAX_DAYS} from today"
        )
        self.data["lessons_period"] = (
            sorted(lessons_period, key=lambda lesson: lesson.start)
            if lessons_period is not None
            else None
        )

        if (
                self.data["lessons_tomorrow"] is not None
                and len(self.data["lessons_tomorrow"]) > 0
        ):
            self.data["lessons_next_day"] = self.data["lessons_tomorrow"]
        else:
            try:
                delta = 2
                while True and delta < LESSON_NEXT_DAY_SEARCH_LIMIT:
                    lessons_nextday = await self.hass.async_add_executor_job(
                        client.lessons, today + timedelta(days=delta)
                    )
                    if lessons_nextday:
                        break
                    else:
                        lessons_nextday = None
                    delta = delta + 1

                if lessons_nextday is not None:
                    self.data["lessons_next_day"] = sorted(
                        lessons_nextday, key=lambda lesson: lesson.start
                    )
                    lessons_nextday = None
                    del lessons_nextday
                else:
                    self.data["lessons_next_day"] = None
            except Exception as ex:
                self.data["lessons_next_day"] = None
                _LOGGER.info("Error getting lessons_next_day from pronote: %s", ex)

        next_alarm = None
        tz = ZoneInfo(self.hass.config.time_zone)
        today_start_at = get_day_start_at(self.data["lessons_today"])
        next_day_start_at = get_day_start_at(self.data["lessons_next_day"])
        if today_start_at or next_day_start_at:
            alarm_offset = self.config_entry.options.get(
                "alarm_offset", DEFAULT_ALARM_OFFSET
            )
            if today_start_at is not None:
                todays_alarm = today_start_at - timedelta(minutes=alarm_offset)
                if datetime.now() <= todays_alarm:
                    next_alarm = todays_alarm
            if next_alarm is None and next_day_start_at is not None:
                next_alarm = next_day_start_at - timedelta(minutes=alarm_offset)
        if next_alarm is not None:
            next_alarm = next_alarm.replace(tzinfo=tz)

        self.data["next_alarm"] = next_alarm

        # Grades
        self.data["grades"] = await self.hass.async_add_executor_job(
            get_grades, current_period
        )
        self.compare_data(
            previous_data,
            "grades",
            ["date", "subject", "grade_out_of", "comment"],
            "new_grade",
            format_grade,
        )

        # Averages
        self.data["averages"] = await self.hass.async_add_executor_job(
            get_averages, current_period
        )

        # Homework (pre-format to avoid accessing _client after strip)
        try:
            homework = await self.hass.async_add_executor_job(client.homework, today)
            homework_sorted = sorted(homework, key=lambda lesson: lesson.date)
            self.data["homework"] = [format_homework(hw) for hw in homework_sorted]
        except Exception as ex:
            self.data["homework"] = None
            _LOGGER.info("Error getting homework from pronote: %s", ex)

        try:
            homework_period = await self.hass.async_add_executor_job(
                client.homework, today, today + timedelta(days=HOMEWORK_MAX_DAYS)
            )
            homework_period_sorted = sorted(
                homework_period, key=lambda homework: homework.date
            )
            self.data["homework_period"] = [format_homework(hw) for hw in homework_period_sorted]
        except Exception as ex:
            self.data["homework_period"] = None
            _LOGGER.info("Error getting homework_period from pronote: %s", ex)

        # "homework" runs to the end of the year: no day enters it at midnight
        self.compare_data(
            previous_data,
            "homework",
            ["date", "subject", "description"],
            "new_homework",
            lambda hw: hw,
        )

        # Information and Surveys
        async def _load_information_and_surveys():
            try:
                date_from = datetime.combine(today - timedelta(days=INFO_SURVEY_LIMIT_MAX_DAYS), datetime.min.time())

                def _get_information_and_surveys():
                    informations, acknowledgments = get_information_and_surveys(client, date_from)
                    # Fetch content while the client is alive, the formatter reads pronotepy's cache
                    for information_and_survey in informations:
                        try:
                            information_and_survey.content()
                            information_and_survey.attachments()
                        except Exception as ex:
                            _LOGGER.info("Error getting information content from pronote: %s", ex)
                    return informations, acknowledgments

                (
                    information_and_surveys,
                    self.data["information_acknowledgments"],
                ) = await self.hass.async_add_executor_job(_get_information_and_surveys)
                self.data["information_and_surveys"] = sorted(
                    information_and_surveys,
                    key=lambda information_and_survey: information_and_survey.creation_date,
                    reverse=True,
                )
                self._information_keys = {
                    information_key(information) for information in information_and_surveys
                }
            except Exception as ex:
                self.data["information_and_surveys"] = None
                self.data["information_acknowledgments"] = {}
                _LOGGER.info("Error getting information_and_surveys from pronote: %s", ex)

        await _load_information_and_surveys()

        # Attributes only: format_information_and_survey may fetch the content
        self.compare_data(
            previous_data,
            "information_and_surveys",
            ["title", "creation_date", "author"],
            "new_information",
            lambda info: {
                "title": info.title,
                "author": info.author,
                "creation_date": info.creation_date,
                "category": info.category,
                "survey": info.survey,
            },
        )

        # Discussions (Pronote order kept: Discussion.date costs one request each)
        # a refused call makes pronotepy reset the session, which breaks the fetches below
        if not self.config_entry.options.get(
            "discussions", DEFAULT_DISCUSSIONS_ENABLED
        ):
            self.data["discussions"] = None
            self.data["unread_messages"] = None
        elif DISCUSSIONS_TAB not in client.communication.authorized_onglets:
            self.data["discussions"] = None
            self.data["unread_messages"] = None
            _LOGGER.debug("Discussions tab not accessible to this account")
        else:
            try:
                (
                    self.data["discussions"],
                    self.data["unread_messages"],
                ) = await self.hass.async_add_executor_job(
                    get_discussions,
                    client,
                    DISCUSSIONS_LIMIT,
                    (previous_data or {}).get("discussions"),
                    (previous_data or {}).get("unread_messages"),
                )
            except Exception as ex:
                self.data["discussions"] = None
                self.data["unread_messages"] = None
                _LOGGER.info("Error getting discussions from pronote: %s", ex)

        # No usable Discussion id in pronotepy: identify by (subject, creator)
        self.compare_data(
            previous_data,
            "discussions",
            ["subject", "creator"],
            "new_discussion",
            format_discussion,
        )
        self.compare_data(
            previous_data,
            "unread_messages",
            ["subject", "creator", "author", "date"],
            "new_message",
            lambda message: message,
        )

        # Absences
        self.data["absences"] = await self.hass.async_add_executor_job(
            get_absences, current_period
        )
        self.compare_data(
            previous_data, "absences", ["from", "to"], "new_absence", format_absence
        )

        # Delays
        self.data["delays"] = await self.hass.async_add_executor_job(
            get_delays, current_period
        )
        self.compare_data(
            previous_data, "delays", ["date", "minutes"], "new_delay", format_delay
        )

        # Evaluations
        self.data["evaluations"] = await self.hass.async_add_executor_job(
            get_evaluations, current_period
        )
        self.compare_data(
            previous_data,
            "evaluations",
            ["name", "date", "subject"],
            "new_evaluation",
            format_evaluation,
        )

        # Punishments
        self.data["punishments"] = await self.hass.async_add_executor_job(
            get_punishments, current_period
        )
        self.compare_data(
            previous_data,
            "punishments",
            ["date", "nature", "giver", "circumstances"],
            "new_punishment",
            format_punishment,
        )

        # iCal
        try:
            # a refused tab makes pronotepy log in again at every refresh
            if ICAL_TAB not in client.communication.authorized_onglets:
                _LOGGER.debug("iCal tab not accessible to this account")
            elif self._ical_retry_day is None or today >= self._ical_retry_day:
                self.data["ical_url"] = await self.hass.async_add_executor_job(
                    client.export_ical
                )
                self._ical_failures = 0
                self._ical_retry_day = None
        except ParsingError:
            # Not published by the school, or one bad response: give up for the day after 3 in a row
            self._ical_failures += 1
            if self._ical_failures >= ICAL_MAX_FAILURES:
                self._ical_retry_day = today + timedelta(days=1)
                _LOGGER.info("iCal export not available, next try tomorrow")
        except Exception as ex:
            _LOGGER.info("Error getting ical_url from pronote: %s", ex)

        # Menus
        try:
            self.data["menus"] = await self.hass.async_add_executor_job(
                client.menus, today, today + timedelta(days=7)
            )
        except Exception as ex:
            self.data["menus"] = None
            _LOGGER.info("Error getting menus from pronote: %s", ex)

        # Overall average
        self.data["overall_average"] = await self.hass.async_add_executor_job(
            get_overall_average, current_period
        )

        # Periods
        raw_periods = None
        raw_current_period = None
        try:
            raw_periods = client.periods
        except Exception as ex:
            _LOGGER.info("Error getting periods from pronote: %s", ex)
        try:
            raw_current_period = current_period
            self.data["current_period_key"] = slugify(
                raw_current_period.name, separator="_"
            )
        except Exception as ex:
            _LOGGER.info("Error getting current period from pronote: %s", ex)

        # determine previous periods (handle only trimestres and semestres)
        supported_period_types = ["trimestre", "semestre", "mi-semestre"]
        period_type = None
        raw_previous_periods = []
        if raw_current_period is not None:
            period_type = raw_current_period.name.split(" ")[0].lower()

        if period_type in supported_period_types and raw_periods is not None:
            for period in raw_periods:
                if (
                        period.name.lower().startswith(period_type)
                        and period.start < raw_current_period.start
                ):
                    raw_previous_periods.append(period)
                    period_key = slugify(period.name, separator="_")

                    self.data[
                        f"grades_{period_key}"
                    ] = await self.hass.async_add_executor_job(get_grades, period)
                    self.compare_data(
                        previous_data,
                        f"grades_{period_key}",
                        ["date", "subject", "grade_out_of"],
                        "new_grade",
                        format_grade,
                    )
                    self.data[
                        f"averages_{period_key}"
                    ] = await self.hass.async_add_executor_job(get_averages, period)
                    self.data[
                        f"absences_{period_key}"
                    ] = await self.hass.async_add_executor_job(get_absences, period)
                    self.compare_data(
                        previous_data,
                        f"absences_{period_key}",
                        ["from", "to"],
                        "new_absence",
                        format_absence,
                    )
                    self.data[
                        f"delays_{period_key}"
                    ] = await self.hass.async_add_executor_job(get_delays, period)
                    self.compare_data(
                        previous_data,
                        f"delays_{period_key}",
                        ["date", "minutes"],
                        "new_delay",
                        format_delay,
                    )
                    self.data[
                        f"evaluations_{period_key}"
                    ] = await self.hass.async_add_executor_job(get_evaluations, period)
                    self.compare_data(
                        previous_data,
                        f"evaluations_{period_key}",
                        ["name", "date", "subject"],
                        "new_evaluation",
                        format_evaluation,
                    )
                    self.data[
                        f"punishments_{period_key}"
                    ] = await self.hass.async_add_executor_job(get_punishments, period)
                    self.compare_data(
                        previous_data,
                        f"punishments_{period_key}",
                        ["date", "nature", "giver", "circumstances"],
                        "new_punishment",
                        format_punishment,
                    )
                    self.data[
                        f"overall_average_{period_key}"
                    ] = await self.hass.async_add_executor_job(
                        get_overall_average, period
                    )

        # Read marks queued by the pronote.mark_as_read action. Applied last: when PRONOTE rejects
        # a request pronotepy logs in again, and what was fetched before is stale for any later call.
        # The information list is then read again so the sensor shows what PRONOTE kept.
        marks, self.pending_marks = self.pending_marks, []
        if marks:
            try:
                await self.hass.async_add_executor_job(apply_read_marks, client, marks)
            except Exception as ex:
                _LOGGER.warning("Error applying read marks to pronote: %s", ex)
            await _load_information_and_surveys()

        # Serialize periods to plain objects (drops back-references to client)
        self.data["periods"] = (
            [_serialize_period(p) for p in raw_periods]
            if raw_periods is not None
            else None
        )
        self.data["current_period"] = (
            _serialize_period(raw_current_period)
            if raw_current_period is not None
            else None
        )
        self.data["previous_periods"] = [
            _serialize_period(p) for p in raw_previous_periods
        ]
        self.data["active_periods"] = self.data["previous_periods"] + (
            [self.data["current_period"]]
            if self.data["current_period"] is not None
            else []
        )

        # Strip _client back-references to allow GC of the client object graph
        for value in self.data.values():
            _strip_client_refs(value)

        return self.data

    def compare_data(
            self, previous_data, data_key, compare_keys, event_type, format_func
    ):
        if (
                previous_data is not None
                and previous_data.get(data_key) is not None
                and self.data.get(data_key) is not None
        ):
            not_found_items = []
            for item in self.data[data_key]:
                found = False
                for previous_item in previous_data[data_key]:
                    if {
                        key: format_func(previous_item)[key] for key in compare_keys
                    } == {key: format_func(item)[key] for key in compare_keys}:
                        found = True
                        break
                if found is False:
                    not_found_items.append(item)
            for not_found_item in not_found_items:
                self.trigger_event(event_type, format_func(not_found_item))

    def trigger_event(self, event_type, event_data):
        event_data = {
            "child_name": self.data["child_info"].name,
            "child_nickname": self.config_entry.options.get("nickname"),
            "child_slug": self.data["sensor_prefix"],
            "type": event_type,
            "data": event_data,
        }
        self.hass.bus.async_fire(EVENT_TYPE, event_data)


def _serialize_period(period) -> SimpleNamespace:
    """Convert a pronotepy Period to a plain object without client back-references."""
    return SimpleNamespace(
        name=period.name,
        start=period.start,
        end=period.end,
    )


def _strip_client_refs(obj, _visited=None):
    """Null out _client back-references on pronotepy objects to allow GC of the client."""
    if _visited is None:
        _visited = set()
    obj_id = id(obj)
    if obj_id in _visited:
        return
    if isinstance(obj, (str, int, float, bool, type(None), datetime, date, timedelta, SimpleNamespace)):
        return
    _visited.add(obj_id)

    if isinstance(obj, (list, tuple)):
        for item in obj:
            _strip_client_refs(item, _visited)
        return

    if isinstance(obj, dict):
        for val in obj.values():
            _strip_client_refs(val, _visited)
        return

    # Null _client if present
    if hasattr(obj, '_client'):
        try:
            obj._client = None
        except (AttributeError, TypeError):
            pass

    # Recurse into sub-objects via __slots__ and __dict__
    for cls in type(obj).__mro__:
        for slot in getattr(cls, '__slots__', ()):
            if slot == '_client':
                continue
            try:
                val = getattr(obj, slot)
            except AttributeError:
                continue
            if val is not None and not callable(val):
                _strip_client_refs(val, _visited)

    for val in getattr(obj, '__dict__', {}).values():
        if val is not None and not callable(val):
            _strip_client_refs(val, _visited)
