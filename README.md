# Pronote integration for Home Assistant

## Installation

### Using the Marketplace (Home Assistant 2026.11 and later)

[![Open your Home Assistant instance and open a repository inside the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=delphiki&repository=hass-pronote&category=integration)

OR

Settings > Marketplace, and search for **Pronote**

### Using HACS (before Home Assistant 2026.11)

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=delphiki&repository=hass-pronote&category=integration)

OR

If you can't find the integration, add this repository to HACS, then:  
HACS > Integrations > **Pronote**

### Manual install

Copy the `pronote` folder from latest release to the `custom_components` folder in your `config` folder.

## Configuration

Click on the following button:  
[![Open your Home Assistant instance and start setting up a new integration of a specific brand.](https://my.home-assistant.io/badges/brand.svg)](https://my.home-assistant.io/redirect/brand/?brand=pronote)  

Or go to :  
Settings > Devices & Sevices > Integrations > Add Integration, and search for "Pronote"

You can choose between two options when adding a config entry.  

### Option 1: using username and password

Use your Pronote URL with username, password and ENT (optional):  
![Pronote config flow](doc/config_flow_username_password.png)

### Option 2: using the QR Code

Install the following Chrome Extension: [QR Code Reader](https://chrome.google.com/webstore/detail/qr-code-reader/likadllkkidlligfcdhfnnbkjigdkmci) (only needed for setup).  

Create the QR Code from your Pronote account:  
![image](doc/generate_qr_code.png)

Use the extension to scan the QR Code:  
![image](doc/scan_qr_code.png)

And copy the JSON ouput that looks like:
```json
{"jeton":"XXXXXXXXXXX[...]XXXXXXXXXXXXXX","login":"YYYYYYYYYYYYYY","url":"https://[id of your school].index-education.net/pronote/..."}
```

Paste it, and enter the PIN code used for the generation:  
![image](doc/config_flow_qr_code.png)

### Parent account

If using a Parent account, you'll have to select the child you want to add:  
![image](doc/config_flow_parent.png)

## Usage

This integration provides several sensors, always prefixed with `pronote_LASTNAME_FIRSTNAME` (where `LASTNAME` and `FIRSTNAME` are replaced), for example `sensor.pronote_LASTNAME_FIRSTNAME_today_s_timetable`.


| Sensor                                    | Description                                          |
|-------------------------------------------|------------------------------------------------------|
| `sensor.pronote_LASTNAME_FIRSTNAME_class` | basic informations about your child's class          |
| `[...]_today_s_timetable`                 | today's timetable                                    |
| `[...]_tomorrow_s_timetable`              | tomorrow's timetable                                 |
| `[...]_next_day_s_timetable`              | next school day timetable                            |
| `[...]_period_s_timetable`                | timetable for next 15 days                           |
| `[...]_timetable_ical_url`                | iCal URL for the timetable (if available)            |
| `[...]_next_alarm`                        | next alarm timestamp based on timetable              |
| `[...]_grades`                            | latest grades (current period)                       |
| `[...]_homework`                          | homework                                             |
| `[...]_period_s_homework`                 | homework for max 15 days                             |
| `[...]_absences`                          | absences (current period)                            |
| `[...]_evaluations`                       | evaluations (current period)                         |
| `[...]_averages`                          | averages (current period)                            |
| `[...]_punishments`                       | punishments (current period)                         |
| `[...]_delays`                            | delays (current period)                              |
| `[...]_overall_average`                   | overall average (current period)                     |
| `[...]_information_and_surveys`           | information and surveys                              |
| `[...]_discussions`                       | discussions (messaging): count, unread messages       |
| `[...]_menus`                             | menus (if available)                                 |
| `[...]_current_period`                    | current period name and dates                        |
| `[...]_periods`                           | list of all periods                                  |
| `[...]_previous_periods`                  | list of previous periods                             |
| `[...]_active_periods`                    | list of active periods (previous + current)          |

For each previous period (e.g. `trimestre_1`), the following sensors are also created:

| Sensor                                    | Description                                          |
|-------------------------------------------|------------------------------------------------------|
| `[...]_grades_trimestre_1`                | grades for the period                                |
| `[...]_averages_trimestre_1`              | averages for the period                              |
| `[...]_absences_trimestre_1`              | absences for the period                              |
| `[...]_delays_trimestre_1`                | delays for the period                                |
| `[...]_evaluations_trimestre_1`           | evaluations for the period                           |
| `[...]_punishments_trimestre_1`           | punishments for the period                           |
| `[...]_overall_average_trimestre_1`       | overall average for the period                       |

The sensors are updated every 15 minutes.

### Marking information as read

Each item of `[...]_information_and_surveys` has a `key`, stable across sessions, and tells whether the school asked to confirm its reading (`acknowledgment_required`) and whether it was confirmed (`acknowledged`, `acknowledged_at`).

The `pronote.mark_as_read` action marks an information as read or unread in Pronote:

```yaml
action: pronote.mark_as_read
data:
  key: 3f2a9c81d0e4      # from the sensor attributes
  read: true             # false to mark as unread
  acknowledge: false     # true to also confirm the reading to the school
```

Read and confirmed are two separate states in Pronote: reading an information never confirms it. Confirming is only done with `acknowledge: true`, the school then sees who confirmed and when, and it cannot be undone. A survey is never confirmed this way (it would get an empty answer): it is only marked as read. The mark is applied by a refresh started right away, so the sensor shows the new state a few seconds later.

## Cards

Cards are available here: https://github.com/delphiki/lovelace-pronote
