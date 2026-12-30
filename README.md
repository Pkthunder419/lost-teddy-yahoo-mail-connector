# Lost Teddy Yahoo Mail Connector

A small independent, open-source, **read-only** Yahoo Mail connector for local MCP clients. It exposes two tools, `search_mail` and `read_mail`, without copying your inbox to another service. This is an early developer release, not a Yahoo or OpenAI product.

## What it does
- Searches INBOX by sender and/or subject, with an explicit date range (default 30 days, maximum one year) and up to 25 metadata results.
- Reads a bounded plain-text excerpt for an opaque short-lived ID returned from search. No attachment download, remote image loading, or link traversal.
- Uses Yahoo IMAP with TLS, read-only mailbox selection (EXAMINE), and BODY.PEEK; no SMTP, forwarding, deletion, marking read, moving, or other mailbox writes.
- Labels email results as untrusted content. Mail text cannot authorize new actions.
- Keeps search IDs in process memory for ten minutes and checks UIDVALIDITY before a read.

## Run locally
Python 3.11+ and a trusted local MCP client. Install the pinned SDK in an isolated virtual environment:
```sh
python -m venv .venv
# Activate the virtual environment for your OS.
python -m pip install -r requirements.txt
PYTHONPATH=. python -m unittest discover -s tests -v
```
Tests use fictional IMAP data and do not connect to Yahoo. The SDK transport test runs a local stdio MCP fixture.

Yahoo's official [IMAP settings](https://help.yahoo.com/kb/imap-settings-sln4075.html) describe a dedicated [app password](https://help.yahoo.com/kb/account/sln15241.html). After verifying you control the mailbox, generate a *separate* revocable app password in Yahoo's security settings, **never your normal Yahoo password**. Keep it in your OS secret manager and inject it into the connector process using the secret manager's supported mechanism. Do not put secret values in source files, shell history, ChatGPT messages, MCP arguments, Git commits, or ordinary client configuration.

The process expects:
- `LT_YAHOO_ACCOUNT`: the authorized Yahoo mailbox address;
- `LT_YAHOO_APP_CREDENTIAL`: host-injected app-specific password (secret);
- `LT_YAHOO_AUTH_MODE`: `app-password` (default).

A future OAuth implementation can set the mode to `oauth-access-token` and inject a short-lived token from a verified, approved provider integration. The XOAUTH2 interface was tested against a fixture only. Yahoo OAuth mail permission, token acquisition/refresh and live OAuth IMAP access are **not yet verified**. The app-password option avoids repeated browser login while the credential remains valid, but Yahoo may revoke it or require reauthorization.

Configure the local MCP client to start `python /absolute/path/to/server.py` over stdio using the virtual environment's Python. No network listener is started. Never run this as a shared multi-user service or make it reachable on a public network. The local host and client must be trusted and authorized for the mailbox. App passwords may grant wider mailbox permissions than this connector exposes; the connector's no-write policy is application-enforced, not a provider-side read-only scope.

Private ChatGPT connection may be possible via [Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels) if the account and workspace permit it, with the separate required authenticated tool connection. Do not expose a public server or skip client authentication. Availability in a personal Dot and live Yahoo connectivity must be established separately. This release is not an installed ChatGPT plugin.

## Project status
15 tests passed locally against fictional mail, including actual MCP stdio roundtrip, read-only commands, bounded results, invalid references, stale mailbox identity, and HTML/attachment isolation. No live Yahoo sign-in or user mailbox test has been conducted. No paid infrastructure or public deployment is required for the local test.

## Support
This is free software under MIT license. Report bugs using fictional reproductions only; never include personal email contents, authentication tokens, app passwords or account data in an issue.
