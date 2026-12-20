# Privacy

This document says exactly what Forget Me reads, what it keeps, and where it can send data.
If the code and this document disagree, that is a bug; please open an issue.

## What is read from your export

Only message headers, and only these:

| Header | Why |
|---|---|
| `From` | Who sent the message |
| `Sender`, `Reply-To`, `List-Unsubscribe` | To find the real company behind an email service |
| `To`, `Delivered-To` | Which of your addresses received it |
| `To`, `Cc` on Sent mail | Which company addresses you wrote to, to check that a request went out |
| `Subject` | Only to look for account words such as "welcome", and words that look like a deletion reply. Not kept (see below). |
| `Date` | First and last seen |
| `X-Gmail-Labels` | To skip Sent mail and to read the Gmail category |

Message **bodies and attachments are never parsed or stored.** The reader stops at the first
blank line of each message and skips the rest.

## What is kept, and where

| Data | Kept? | Where |
|---|---|---|
| Your `.mbox` file | No | Never written. It is streamed from the browser through the app. |
| Copies of any part of the export | No | Nothing is written to disk during analysis. |
| Analysis results (companies, counts, dates) | In memory only | Lost when the app stops. |
| Recipient addresses of your Sent mail, with message counts per day | In memory only | Used for the request checks. Not exported and not written to disk. |
| Message counts per day, per company | In memory only | Used for the "since the request" checks. Not exported. |
| Example subject lines | No, unless you pass `--keep-subjects` | In memory only, and in exports only in that mode. |
| Your triage decisions | Yes | `triage.json`. In the downloadable app: `~/Library/Application Support/Forget Me` (Mac) or `%LOCALAPPDATA%\Forget Me` (Windows). With Docker: the `forget-me-data` volume. Otherwise `--data-dir`. Permissions `0600` on Unix. |
| The running app's address and token (downloadable app only) | While it runs | `instance.json` next to `triage.json`, readable only by your account, so a second copy can open the first one's tab. Deleted when the app stops. The token changes every time it starts. |
| Why the app could not start (downloadable app only) | Only if it failed | `startup-error.txt` next to `triage.json`. It holds the error message and no mail data. |

`triage.json` holds, for each company: the domain or sender key, the status you chose, your
notes, the request date, and when you last changed it. Your notes can contain personal
information, so treat this file as sensitive. With Docker, `docker compose down -v` deletes it.
In the downloadable app, delete the folder above.

## Network

- The app makes **no outgoing requests**. There are no CDNs, fonts, analytics or telemetry.
- The browser UI loads only from the app itself. Its Content Security Policy blocks anything else.
- **Network guard (every setup).** When the app starts, it installs a Python audit hook. The hook
  refuses every connection, data packet and name lookup that is not for this computer
  (`127.0.0.1`, `::1` or `localhost`), before anything is sent. Once installed it cannot be
  turned off while the app runs. It covers the app's own Python process. It does not cover other
  programs, or the short-lived helper that opens your browser.
- **Docker adds a second, stronger barrier.** The app container is on a Docker network with no
  route to the internet, which the operating system enforces, not the app.
- **The downloadable app has the network guard only.** Its "no network" promise is enforced
  inside the app's own process, not by the operating system. If you want the operating-system
  guarantee, use the Docker setup.
- The proxy container has an outward-facing network connection, because Docker needs one to
  publish the port. The proxy code only forwards bytes; it contains no file-writing code and
  no logging. It holds no data.
- The app listens only on the loopback address of your computer (or, in Docker, on the internal
  network). Requests must carry the correct `Host` and `Origin` and a per-run token, which
  protects against other websites in your browser.

## Email drafts (optional)

- The **Draft emails** tab lists each company decided Delete, with a letter and an address box. The address you type is saved in the triage file. Your name and your own email address are typed by you, never read from the mail, and are remembered in this browser only. The letter names your address only if you have entered it.
- The app builds the letter on your computer and sends nothing.
- **Opening a Gmail link is a network request**, made by your browser, not by the app. The link opens Gmail's compose page with the recipient, subject and letter in the address. Gmail then receives them, as it would if you typed the message yourself. Nothing is sent until you press Send in Gmail.
- Check each address on the company's own page before you send.

## Logs

- The only thing printed at startup is the local address with the token. Keep that link private.
  The downloadable app prints nothing. It opens the link in your browser itself.
- Requests are not logged. Paths can contain company names, so they are kept out of the log.

## What the app does not do

- It does not send any requests to companies. It only helps you track them. The request
  letter is text you copy and send yourself from your own mail program.
- It does not look up company contact details online.
- It does not share your data with anyone, and has no accounts.

## Your responsibilities

- Copying a request letter puts it on your computer's clipboard. The letter includes the
  email addresses the company wrote to. A clipboard manager or clipboard sync may keep a copy.
- Keep the token link and `triage.json` private.
- Opened Gmail links stay in your browser history.
- Do not commit your export, your CSV exports or `triage.json` to a repository. The `.gitignore`
  and `.dockerignore` files exclude these patterns, but check before you push.
