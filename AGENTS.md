# AGENTS.md

Home Assistant custom integration for PRONOTE, built on pronotepy (pinned, maintenance only).
There is no test suite: a change is only as good as the testing done on a real PRONOTE account.

## Scope

- One subject per PR: a fix or a feature. Unrelated changes go in separate PRs.
- Keep the diff small. A fix is usually under 50 lines, a feature should stay reviewable.
- A fix does not change behavior. A feature does not change existing behavior either: it adds,
  ideally opt-in or as a new entity/attribute/event.
- For a bigger feature, open an issue first to check the maintainer wants it.
- No refactoring, renaming or reformatting of untouched lines.
- Check open PRs and issues first: don't duplicate work already in progress.
- No new tests, CI, linters or tooling in a functional PR.
- Login, ENT and missing fields belong to pronotepy. Only work around it when something is
  broken or missing, in `pronotepy_hotfix.py` or a dedicated module.

## Code

- `coordinator.py` does every pronotepy call, through `hass.async_add_executor_job`.
- Each call is wrapped in `try/except Exception`: the key is set to `None` and a `_LOGGER.info`
  is logged. One failing call must never fail the whole update.
- No network access and no `_client` in entities (`native_value`, `extra_state_attributes`).
  Format the data in the coordinator (`pronote_formatter.py`).
- Don't add Pronote requests without a bound (constant in `const.py`). Every extra login counts
  towards the account lockout.
- Never log credentials, tokens or a whole `user_input`.
- Don't change an existing `name`, `unique_id`, `entity_id` or `coordinator.data` key.
- New entity: `translation_key`, entries in `strings.json`, `translations/en.json` and
  `translations/fr.json`, an icon in `icons.json`, and a line in the README.
- Reuse `PronoteGenericSensor` / `PronotePeriodRelatedSensor` before writing a new sensor class.
- Events go through `compare_data`, are named `new_<singular>`, and their compare keys must
  exist in the formatted dict.
- pronotepy hotfixes wrap the original method when possible; a copied method is pinned to
  `PATCHED_PRONOTEPY_VERSION`.
- `manifest.json`: don't touch `version`, don't add a dependency HA Core already provides.
- Black style. Log with `%s`, not f-strings.

## Code comments

- Default to no comment. Most changes need none.
- When one is needed: one or two lines, in English, explaining a why the code can't show
  (a Pronote quirk, a pronotepy bug, a link to an issue).
- Don't describe what the code does, don't narrate the change ("fixed", "now", "new"),
  don't reference the PR or the conversation that produced it.
- No comment blocks, no section banners, no docstring longer than the function.
- Don't add, reword or remove comments on lines you don't otherwise change.

## Testing

Before opening a PR, run the change on a real Home Assistant instance with a real account and
report it in the PR:

- student or parent account, QR code or username/password, ENT if any;
- what was checked (entities, attributes, events, logs without new errors);
- for a fix: the log or traceback before, and after;
- for a feature: what it produces on a real account (state, attributes, event payload).

If it could not be tested on a real account, say so. Don't claim a test you didn't run.

Your account is one setup among many. The integration runs for thousands of families, so a
change that works for you can still break for others. Don't fix only your own case: go through
the other setups and check, at least by reading the code, that nothing breaks for them:

- student and parent accounts, parents with several children, one config entry per child;
- QR code, username/password and every ENT;
- schools where a tab is closed or unused (grades, evaluations, menus, discussions, homework);
- empty data, holidays, no current period, start and end of the school year;
- first update after a restart (no previous data) and existing entries created by an older
  version (missing config keys or options);
- Pronote down, a request failing halfway, a token refused.

When a setup can't be tested, say which one in the PR.

## Commits and PR

- Conventional commits, lowercase, no final period: `fix(coordinator): ...`, `feat(sensor): ...`.
- The PR title ends up in the changelog: same format.
- Target `main`.

## Writing PR descriptions, issues and comments

The maintainer reads everything on his free time. Write for someone who has one minute.

- Same language as the issue or the discussion (French or English).
- Short. A PR description fits on a screen: usually under 10 lines.
- Fix PR: symptom (exact error or log line), cause in one sentence, what the fix does, how it
  was tested, `Fixes #n`.
- Feature PR: the use case in one or two sentences, what it adds (entity, attribute, event,
  option), an example of the result, how it was tested, `Closes #n` if there is an issue.
- If something was deliberately left out, one line on it.
- Issue: what happens, what was expected, HA and integration version, account type and login
  method, the relevant log lines (credentials removed).
- Comment: answer the question asked, nothing else.
- Plain sentences and a few bullets. No headings, tables, emoji lists, bold everywhere,
  summaries of the summary.
- Don't paraphrase the diff file by file: it's right below.
- No marketing or filler ("comprehensive", "robust", "this PR aims to..."), no defensive
  justification.
- Don't paste long logs inline: only the lines that matter.
