# WAFlow AI design: "Tiffin codes"

Values live in `apps/web/src/styles.css` (`:root`). This file says what they are for.

## Idea

Like the painted codes on lunch tins: each business has a two-letter mark that is recognised at a glance, and
the list is sorted by who needs the operator.

## Colour

| Use | Value |
| --- | --- |
| Top bar, primary buttons | `#12343b` |
| Selected navigation, unread count, focus ring | `#f0b323` |
| Page / card | `#eef2f2` / `#ffffff` |
| Text / quiet text | `#10262b` / `#47606a` |
| Act now / Check today / Watch / All clear | `#b3201a` / `#9a4700` / `#6b5300` / `#1e6b43` |

Warning colours mean a warning and nothing else, and are always written out in words. Mark colours are a
separate set (`services/attention.ts`) with no red in it.

## Type

Hind 400, 600, 700, served by the app (`@fontsource/hind`). Tabular numerals.

## Parts

- `TopBar`, `Mark`: `apps/web/src/pages/Shell.tsx`.
- A page section is a white card. A section inside a card is divided by a line, never a second card.
- A business card: mark, name, level, one sentence of reason, three figures, then its closed panels.
  "Act now" adds a full red edge. An opened panel takes the whole row.
- Irreversible actions have a red outline and keep their confirm step.
- One-form pages (sign in, password, invitation) are a single narrow card.

## Attention levels

Decided in `services/attention.ts` from figures the API already returns. Change the rules there, with their tests.

## Controls

- Icons: `pages/Icon.tsx`, one stroke and weight, always beside words.
- Sections of a business's screens are tabs in the top bar; parts stay mounted so typing and polling survive.
- Disclosures look like accordion rows. A business's admin actions sit under one "Manage" row.
- On/off is a switch (`role="switch"`). Uploads use a drop area that also opens the file chooser.
- Dropdowns are native `select`, so keyboard and screen readers behave as usual. The open list is styled only
  where the browser supports `appearance: base-select`.
- Sign-in carries an original drawing (`pages/SignInArt.tsx`) and only claims the product already meets.
- Connected or active is a green tick, anything else a red cross (`StatusIcon`), with its words for screen
  readers and on hover. A problem that needs action is still written out.
- One login belongs to one business (enforced by the server), so there is no business picker in normal use.
