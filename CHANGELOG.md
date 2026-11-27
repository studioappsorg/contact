# Changelog

## 0.3.0

- Activity timeline on people and organisations (an organisation's includes its people's):
  notes, calls (direction, minutes) and meetings, logged from a quick-log bar, back-datable,
  editable; filter chips by type; newest first with paging.
- System entries for changes that matter: added, stage changed, owner changed, joined an
  organisation, contact permissions changed.
- "Last contact" kept per person and organisation (for follow-up filters in 0.6).
- The person's notes become "Background"; day-to-day notes go on the timeline.
- Change history (audit trail) on every record, from 0.1, now covering activities too.

## 0.2.0

- Organisations: details, address, tags, custom fields, owner; people linked with a role.
- Lifecycle stages (Lead → Prospect → Client → Past client), editable, coloured and ordered;
  removing one moves its people to another.
- Tags on people and organisations; rename (onto another merges), delete, counts.
- Custom fields for people and organisations: text, number, date, choice, yes/no; archive.
- Consent: do not contact, do not email, marketing consent — each change kept with its source.
- People list filters: stage, tag, organisation, consent; person page stage switcher.

## 0.1.0

- Project on the MailStudio stack: FastAPI + SQLite, Preact web app, Docker image, CI.
- First-run setup, login, accounts (one database each), users with Owner/User roles, API keys.
- People: names, several emails/phones/addresses with a primary, owner, time zone, notes;
  search by name, email, phone or job title; keyset paging; soft delete; change history.
- Runs standalone or under a base path (`/clients/`) beside StudioHub.
- StudioHub tabs: embedded mode (hub chrome hidden), studio-bridge messages (title, route,
  dirty, badge, open, keys), theme from the hub, `frame-ancestors 'self'`.
