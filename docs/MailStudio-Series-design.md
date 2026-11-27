# MailStudio Series — Design (draft)

Studio Apps · Gavin Melhuish · Draft 27 Nov 2026

---

## 1. What a Series is

A **Series** is a set of designed emails sent to each subscriber on their own schedule, counted from the moment they join. Typical uses:

- A week of free material, one email a day, as a taster of your offers
- A welcome or onboarding series for new customers
- A short course delivered by email

A **campaign** sends one email to everyone at once. A **series** sends the same emails to everyone, but each person starts on their own day. Someone who joins on Tuesday gets day 1 on Tuesday. Someone who joins on Friday gets it on Friday.

Personal, edited-per-client follow-ups are **not** part of this. They live in the CRM (see the CRM design, §2). The CRM can enrol a contact in a series.

---

## 2. Building a series

- **Series settings:** name, from name/address (any verified sending domain), the list it belongs to, status (Draft / Active / Paused / Archived).
- **Steps:** an ordered list. Each step is:
  - an email built in the normal MailStudio editor (templates, sections, dark mode, merge fields)
  - a **delay**: "Immediately", or *n* days after joining / after the previous step
  - a **send time**: a time of day in the subscriber's timezone (falling back to the account timezone), e.g. 8:00 am
  - an option to **skip weekends** (move to Monday)
- **Timeline view:** the series is shown as a vertical day-by-day timeline (Day 0, Day 1 … Day 7) with each email's subject and a preview. Steps can be dragged to reorder.
- **Test send:** send the whole series to yourself at once, or step by step.

---

## 3. Joining (enrolment)

A subscriber can be enrolled:
1. **Automatically when they join the series' list**, e.g. through a signup form on your website or FormStudio
2. **By hand** from a subscriber's page, or in bulk from a saved segment ("start everyone in this segment now")
3. **Through the API:** `POST /api/v1/series/{id}/enrolments`. FormStudio, the CRM or the business website calls this.

Rules:
- Each person can be in a given series **once at a time**. Re-enrolling after they finish is allowed only when the series' "Allow re-enrol" setting is on.
- Consent is required, using MailStudio's existing list consent (with optional double opt-in). The consent source and time are recorded on the enrolment.
- An **existing-subscriber choice** is offered when a series is activated on a list that already has members: start them all now, or only new joiners.

---

## 4. Leaving

An enrolment ends when:
- the last step is sent (**Completed**)
- the person **unsubscribes**. The footer offers "Stop this series" or "Unsubscribe from everything"
- the address **hard-bounces** or is marked as spam
- an **exit rule** fires (optional per series): joined another list, got a tag, or the CRM reports them as a client or deal won
- it's **stopped by hand** or through the API

---

## 5. Changing a live series

- Editing a step's content affects only emails **not yet sent**.
- Adding a step at the end: people already in the series get it on schedule. People who finished do not, unless "Send new steps to completed subscribers" is chosen when saving.
- Removing a step: unsent copies of it are cancelled.
- **Pausing** a series holds every pending email. Resuming offers "send missed emails now" or "shift everyone's schedule forward".

---

## 6. Sending and scheduling

- A **scheduler** runs inside the MailStudio server process (no separate worker, keeping the one-press Run and Debug setup). Each minute it picks up due steps and puts them in the normal send queue.
- Series emails go through the same sending providers (SMTP, Postmark, Mailgun, SMTP2GO, AuthSMTP, the mailstudio.email relay) and respect each provider's rate limits and daily caps. Example: the relay's starter cap is 500 a day.
- If a cap is reached, the rest of the due emails roll over to the next day. Each step keeps its send time, and the series report shows a warning.
- Every email gets the standard unsubscribe footer, a List-Unsubscribe header and the business's postal/sender details.

---

## 7. Reporting

- **Per series:** active, completed and stopped counts; drop-off by step
- **Per step:** sent, opened, clicked, unsubscribed, bounced
- **Per subscriber:** where they are in each series, what they've opened, and what's scheduled next

---

## 8. Integration

### API
| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/series` | List series |
| POST | `/api/v1/series/{id}/enrolments` | Enrol by email (creates the subscriber if consent is supplied) |
| GET | `/api/v1/series/{id}/enrolments?email=` | Enrolment status |
| DELETE | `/api/v1/series/{id}/enrolments/{eid}` | Stop an enrolment |

### Webhooks / events (to the CRM and others)
`series.enrolled`, `series.step_sent`, `series.opened`, `series.clicked`, `series.completed`, `series.stopped` (with a reason)

The CRM uses these to show progress on the contact's timeline and for its *Wait until series finished* step.

### StudioHub tabs
A series is a normal MailStudio screen, so it works embedded in a hub tab. Links from the CRM open it with `app:open` (`/mail/series/{id}`).

---

## 9. Iteration plan

| Step | Contents |
|---|---|
| S1 | Data model (series, steps, enrolments, step sends), series builder with timeline view, test send |
| S2 | Scheduler, enrolment on list join and by hand, send time / timezone / skip weekends |
| S3 | Leaving: unsubscribe choice, bounces, manual stop; changing and pausing a live series |
| S4 | Reporting (series, step, subscriber) |
| S5 | API and webhooks; exit rules; FormStudio and CRM hooks |

**Scheduling (decided 27 Nov 2026):** Series is a MailStudio feature with no release set yet. If the CRM needs it before then (CRM 0.9: "Add to MailStudio series" / "Wait until series finished"), S1–S5 are added to the scheduled work at that point.

---

## 10. Open questions
1. **Delay basis:** count steps from joining, from the previous step, or offer both?
2. **Unsubscribe default:** should the footer's main link be "Stop this series" or "Unsubscribe from everything"?
3. **Re-enrol:** off by default?
4. ~~Release~~: decided. No set release; pulled into scheduled work when the CRM needs it (§9).
