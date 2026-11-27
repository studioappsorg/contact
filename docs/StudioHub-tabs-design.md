# StudioHub Tabs — Design (draft)

Studio Apps · Gavin Melhuish · Draft 27 Nov 2026

---

## 1. Goal

When a user signs in to StudioHub, they can open any Studio app they have access to as a **tab inside the hub**. The model is the open-chart tabs in AstrologyStudio: one bar along the top, one tab per open item, and switching tabs keeps your place.

Every app **must still work standalone** at its own address. Embedding is a mode the app switches into. It is not a separate build.

### Non-goals
- One combined frontend. Apps stay separate codebases with separate releases.
- Third-party apps in tabs. Only first-party Studio apps for now (see §8 for later).
- Split view or side-by-side tabs in v1.

---

## 2. Architecture

```
┌─────────────────────────────────────────────────────────────┐
│ StudioHub shell                                             │
│ [logo] [Mail ✕] [Ledger · Acme ✕] [CRM ✕] [+]   [user ▾]    │  ← hub tab bar
├─────────────────────────────────────────────────────────────┤
│ <iframe src="/ledger/?embed=hub">  (active, visible)        │
│ <iframe src="/mail/?embed=hub">    (hidden, still loaded)   │
│ <iframe src="/clients/?embed=hub">     (hidden, still loaded)   │
└─────────────────────────────────────────────────────────────┘
```

- **StudioHub shell:** a small Preact app. It draws the tab bar, launcher, user menu and the light/dark toggle, and manages the iframes.
- **Each tab is one iframe** pointing at the app's normal URL with `?embed=hub`.
- **Hidden tabs stay mounted**, hidden with CSS and never removed from the page, so their state survives switching. Idle tabs can be unloaded (§5.4).
- **A message bridge** (`postMessage`) links the hub and each app. Both sides use one small shared library, `studio-bridge.js`.

---

## 3. Hosting and origins

Tabs depend on the hub and the apps sharing **one origin**. Then the session cookie is shared, browser storage works normally, and no cross-origin workarounds are needed.

### 3.1 URL layout (hosted and self-hosted)

| Path | Serves |
|---|---|
| `/` | StudioHub sign-in, then the hub shell |
| `/mail/` | MailStudio |
| `/ledger/` | LedgerStudio |
| `/forms/` | FormStudio |
| `/booking/` | BookingStudio |
| `/clients/` | ClientStudio |

- **Hosted:** `mycompany.getstudioapps.com/<app>`. This is already decided.
- **Self-hosted:** the hub and apps live on **`studio.<domain>`** (e.g. `studio.mydomain.com/<app>`). The shared Caddy edge (`studioapps` / edge.sh) routes each path to the app's container.
- **Business website on the same server:** the owner's site runs at the root domain (`mydomain.com`) on the same Caddy and calls app API endpoints directly, e.g. public form submission or booking availability. Each app's API therefore needs an owner-set **CORS allowlist** of site origins, applied only to its public endpoints. Signed-in endpoints stay same-origin only.
- Every app must run correctly under a **path prefix** (base URL setting, asset paths and API paths all relative to it). This is the main change for apps that currently assume `/`.

### 3.2 Standalone
- Opening `studio.example.com/ledger/` directly gives the full standalone app, still signed in through the StudioHub session.
- An app installed on its own without StudioHub (its own Caddy, its own hostname, local login) works as it does today. It simply never appears in a hub.
- **v1 does not support** embedding an app that lives on a *different* hostname from the hub. That needs third-party cookies or a token handover, so it's left for later if it's ever needed.

### 3.3 Security headers
- Apps send `Content-Security-Policy: frame-ancestors 'self'` (plus `X-Frame-Options: SAMEORIGIN` for older browsers). Only the hub on the same origin can frame them.
- The hub only creates iframes for app IDs in its installed-apps registry, never for arbitrary URLs.
- Bridge messages are accepted only when `event.origin` matches the hub origin and `event.source` is a known tab's iframe.
- No `sandbox` attribute for first-party apps, because it would break storage, downloads and pop-ups. All the code is ours.

---

## 4. Embedded mode in each app

### 4.1 Detection
An app is embedded when **both** of these are true:
1. The URL has `?embed=hub` (kept through in-app navigation by the bridge library), and
2. `window.top !== window.self`, and the hub completes a handshake (`hub:hello` → `app:ready`) within 2 s.

If the handshake fails, the app falls back to standalone mode. A copied URL never leaves an app stuck without its chrome.

### 4.2 What changes when embedded

| Element | Standalone | Embedded |
|---|---|---|
| App logo top-left | Shown | Hidden (the hub tab shows the app icon) |
| App switcher | Shown | Hidden (the hub's launcher replaces it) |
| Sign-out / user menu | Shown | Hidden (the hub owns these) |
| Top toolbar with sections | Shown | **Shown.** It's the app's own navigation |
| Light/dark toggle | Shown | Hidden; follows the hub |
| Page `<title>` | Browser tab | Sent to the hub as the tab label |

The MailStudio UI principle (everything visible, one top toolbar) still holds inside a tab. Only the hub-level items move up into the hub.

### 4.3 Per-app checklist
1. Runs under a path prefix (§3.1).
2. Sends the `frame-ancestors` / `X-Frame-Options` headers.
3. Includes `studio-bridge.js` and calls `StudioBridge.init({ appId })`.
4. Hides the hub-owned chrome when `StudioBridge.embedded` is true.
5. Reports title, route, dirty state and badges through the bridge.
6. Handles `hub:navigate` (open a deep link) and `hub:theme`.
7. Accepts the StudioHub session, which it already does under the StudioHub sign-in work.

---

## 5. Hub behaviour

### 5.1 Tabs
- **A tab** is `{ id, appId, route, title, icon, badge, dirty, loaded }`.
- **New tabs** open from the **+** launcher, which shows the apps the user can access, the same list as the hub dashboard.
- **Same app twice:** allowed. Useful for two LedgerStudio entities or two CRM contacts side by side. The label shows the app plus context, e.g. "Ledger · Acme".
- **Reorder** by dragging; **close** with ✕ or middle-click.
- **Closing a dirty tab** (the app has reported unsaved changes) asks for confirmation first.
- **Overflow:** tabs shrink to a minimum width, then scroll, with a "more tabs" list at the right.

### 5.2 Hub URL and deep links
- The hub's address bar follows the active tab: `/hub/<appId>/<app route>`, e.g. `/hub/ledger/invoices/1042`.
- Refreshing or bookmarking that URL reopens the hub with that tab focused at that route.
- When an app navigates internally, it reports `app:route`, and the hub updates its URL with `replaceState` (no extra history entries).
- **Back/forward** acts inside the active tab's iframe, as the browser already does for frames.

### 5.3 Saved session
- Each user's open tabs (order, routes, active tab) are stored in StudioHub's SQLite and restored at the next sign-in.
- Restored tabs **load lazily**: only the active tab loads straight away, and the others load the first time they're clicked.

### 5.4 Memory limits
- Up to **8 loaded tabs** by default (decided; configurable). Beyond that, the least recently used tab not marked dirty is unloaded. Its iframe is removed, but the tab keeps its title and route and reloads when clicked.
- Dirty tabs are never unloaded automatically.

### 5.5 Theme
- The hub's light/dark toggle (linen / navy) is the single control. Changing it sends `hub:theme` to every loaded tab.
- New tabs get the current theme in the handshake, so they don't flash the wrong theme.

### 5.6 Keyboard
**Modifier: Alt + Shift on Windows/Linux, Option + Shift on Mac.** This combination is reserved for the hub, and apps must not use it for their own shortcuts.

| Shortcut | Action |
|---|---|
| Ctrl/Cmd + K | Quick switcher: type to jump to an open tab or open an app |
| Alt/Option + Shift + N | New tab (launcher) |
| Alt/Option + Shift + W | Close tab |
| Alt/Option + Shift + [ / ] | Previous/next tab |
| Alt/Option + Shift + 1–9 | Go to tab n |

Combinations ruled out:
- **Ctrl/Cmd + Alt:** on Mac, Cmd+Option+arrows already switch browser tabs; on Windows, Ctrl+Alt acts as AltGr on many non-US keyboards and types characters.
- **Ctrl + Shift:** Ctrl+Shift+T/W/N are browser commands.
- **Alt alone:** Alt+←/→ is browser back/forward, and Alt+letter opens browser menus.
- **Arrow keys:** Option+Shift+arrows select by word in text fields on Mac, so the bracket keys are used instead.

Browser-reserved keys (Ctrl+T, Ctrl+W) are left alone. When an iframe has focus, the bridge library catches these combinations and forwards them to the hub as `app:key`.

### 5.7 Phone
- Below ~768 px the tab bar becomes a single app title with a dropdown listing open tabs and the launcher.
- Only the active tab stays loaded on a phone.

---

## 6. Bridge protocol

All messages: `{ v: 1, type, tabId, payload }`.

### Hub → app
| Type | Payload | Purpose |
|---|---|---|
| `hub:hello` | `{ tabId, theme, user, locale }` | Handshake |
| `hub:theme` | `{ theme }` | Light/dark changed |
| `hub:navigate` | `{ route }` | Open a route in this tab |
| `hub:visibility` | `{ active }` | Tab shown/hidden (pause polling, etc.) |
| `hub:close-request` | `{}` | Hub wants to close; app replies with dirty state |

### App → hub
| Type | Payload | Purpose |
|---|---|---|
| `app:ready` | `{ appId, version }` | Handshake reply |
| `app:title` | `{ title }` | Tab label |
| `app:route` | `{ route }` | Sync the hub URL |
| `app:dirty` | `{ dirty }` | Unsaved changes flag |
| `app:badge` | `{ count }` | Count on the tab (e.g. CRM tasks due) |
| `app:open` | `{ appId, route, newTab? }` | Open another app or record |
| `app:key` | `{ combo }` | Forwarded hub shortcut |
| `app:toast` | `{ level, text }` | Optional: show a hub-level notice |

### Opening across apps
`app:open` is how the apps link to each other inside the hub. Example: the CRM sends `{ appId: "ledger", route: "/quotes/88" }`. The hub focuses an existing Ledger tab at that route, or opens one.

When an app is **standalone**, `StudioBridge.open()` falls back to a normal link (`/ledger/quotes/88`) in a new browser tab. App code calls the same function in both modes.

---

## 7. Shared library: `studio-bridge.js`

A small library (~3 KB, no dependencies) published with the Studio Apps shared UI package.

```js
StudioBridge.init({ appId: 'crm' })   // handshake, sets .embedded
StudioBridge.embedded                 // true | false
StudioBridge.setTitle('Jane Smith')
StudioBridge.setRoute('/contacts/41')
StudioBridge.setDirty(true)
StudioBridge.setBadge(3)
StudioBridge.open('ledger', '/quotes/88')
StudioBridge.on('theme', fn)
StudioBridge.on('navigate', fn)
StudioBridge.on('visibility', fn)
```

The hub uses the matching host side, `StudioBridge.host`, in the same package.

---

## 8. Later
- Embedding apps on another hostname (token handover).
- Third-party apps in tabs (sandboxed, separate origin).
- Split view (two tabs side by side).
- Pinned tabs that always open at sign-in.
- DashboardStudio as the hub's home tab.

---

## 9. Iteration plan

| Step | Contents |
|---|---|
| T1 | Shared Caddy path routing for the hub plus MailStudio under one hostname; MailStudio runs under `/mail/` |
| T2 | `studio-bridge.js` (app and host sides), handshake, embedded detection, security headers |
| T3 | Hub shell: tab bar, launcher, open/close/switch, hidden-but-loaded iframes, theme sync |
| T4 | MailStudio embedded mode: chrome hiding, title/route/dirty reporting. **End-to-end milestone** |
| T5 | Hub URL sync and deep links, saved and lazily restored sessions |
| T6 | Cross-app `app:open`, badges, keyboard forwarding, dirty-close confirm |
| T7 | Memory limit and unloading, phone layout |
| T8 | Roll out to LedgerStudio, FormStudio, BookingStudio, then CRM, using the §4.3 checklist |

This matches the existing priority: get StudioHub working end to end with MailStudio first.

---

## 10. Decisions (27 Nov 2026)
1. **Loaded-tab limit:** 8 before idle tabs unload.
2. **Hostname:** hub and apps on `studio.<domain>`, with the business website on the root domain of the same server calling app APIs (§3.1).
3. **AstrologyStudio:** not embedded. It's a different kind of application, and StudioHub tabs are for the similar-purpose business apps.
4. **Shortcuts:** Alt/Option + Shift for hub shortcuts, plus Ctrl/Cmd + K quick switcher (§5.6).
