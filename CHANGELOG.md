# Changelog

## 0.1.0

- Project on the MailStudio stack: FastAPI + SQLite, Preact web app, Docker image, CI.
- First-run setup, login, accounts (one database each), users with Owner/User roles, API keys.
- People: names, several emails/phones/addresses with a primary, owner, time zone, notes;
  search by name, email, phone or job title; keyset paging; soft delete; change history.
- Runs standalone or under a base path (`/clients/`) beside StudioHub.
- StudioHub tabs: embedded mode (hub chrome hidden), studio-bridge messages (title, route,
  dirty, badge, open, keys), theme from the hub, `frame-ancestors 'self'`.
