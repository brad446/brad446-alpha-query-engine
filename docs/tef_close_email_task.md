# Claude desktop scheduled task: tef-close-email

Brad 2026-12-15: "Email it to me" ... "sends the update at 3:31 est each day" (to trade at the close).

- Name: `tef-close-email`
- Schedule: weekdays 15:31 (America/New_York). Desktop app open; it is the same kind of task as `ibkr-trade-report-pull`.
- Connector: Gmail.
- Folder: the engine repo on Brad's machine.

## Prompt (paste as the task's prompt)

Read `tef/email.json` in this folder. Send an email only if `date` is today's date (America/New_York) and `mode` is `close`.

- If it qualifies: send ONE email with the Gmail connector to my own address (the account you are signed in to; do not send to anyone else).
  Subject = the file's `subject`. HTML body = the contents of the file at `html_file`. Attach the file at `csv_file` (text/csv).
- If `tef/email.json` is missing, not dated today, or `mode` is not `close`: send ONE short email to my own address, subject
  "TEF CLOSE sheet NOT BUILT <today>", saying which of those it was and the last 20 lines of `logs/tef_close.log`.

Never send more than one email per run. Never place, stage or change an order. Do not edit any file.
