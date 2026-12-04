# Design system

A focused workspace for thoughtful development. DevLoop borrows the quiet
structure of Codex: persistent navigation, a clear work area, and controls that
stay focused on the objective.

## Principles

**Lead with the work.** Projects and their current feature occupy the main surface.
Infrastructure explanations belong in settings help and documentation.

**Make state legible.** “Saved” means persisted. “Not connected” means no connection
has been established. “Execution unavailable” means nothing runs. Never replace
those states with an optimistic success badge or a simulated assistant message.

**Use restraint.** Neutral surfaces, thin borders, readable text and intentional
spacing establish hierarchy. Color identifies focus and errors. Avoid decorative
gradients, oversized dashboards, redundant panels and status dots with no meaning.

## Shared tokens

| Token | Value | Use |
| --- | --- | --- |
| Canvas / surface | `#ffffff` | Main workspace and forms |
| Sidebar | `#f8f8f8` | Persistent navigation |
| Subtle surface | `#f5f5f5` | Secondary controls and saved messages |
| Primary text | `#202020` | Titles, body, primary controls |
| Secondary text | `#6b6b6b` | Descriptions and metadata |
| Border | `#e9e9e9` | Dividers and structural edges |
| Focus | `#3b73ba` | Visible keyboard outlines |
| Error | `#a42e31` | Invalid or failed actions |

Application tokens live in `src/devloop/web/static/app.css`. The documentation
uses the same palette in `docs_theme/css/docs.css`; update both when the system
changes. Use the existing system-font stack without external font requests.
Body and input text is 16px, regular labels at least 14px, and secondary metadata
12–13px. Keep line height near 1.6–1.8 for prose. Never use tiny text to make a
layout fit.

## Layout and components

- Desktop: a 248px sidebar, a quiet top bar and a bounded main work area.
- Forms: a narrow readable column, persistent labels, nearby help and one clear
  primary save action. Preserve valid input when validation fails.
- Project: one objective, one Marche/Arrêt button, three progress phases and verified
  releases. Configuration is a separate link, with no second execution control.
- Navigation: outline SVG icons from the shared macro, a neutral selected state,
  consistent labels and real links. No decorative arrows or retired product tabs.
- Small screens: a collapsible workspace sidebar, one-column forms and cards,
  wrapping toolbars, and no page-level horizontal overflow at 320px.
- Documentation: matching navigation and typography, searchable content,
  bounded prose width, scrollable code/tables, and contextual contents navigation.

## Accessibility and behavior

Use semantic links, buttons, forms, headings and landmarks. Give every input a
visible label and every icon-only control an accessible name. Retain the skip
link, visible focus, sufficient contrast, sensible tab order, mobile focus
containment and Escape handling. Primary actions have at least a 44px target.
Respect reduced-motion preferences. Do not rely on hover or color alone.

Do not put business state in localStorage. Browser enhancements may manage
transient navigation state; the server validates and persists application data.
Every business action has the corresponding documented API contract. Loading,
empty, saved, invalid and unavailable states must describe real behavior.

## Review a change

Check the empty workspace, a populated project, a long project name and objective,
integration forms, invalid form input and a documentation page. Test keyboard
navigation and widths of 320px, 768px and a desktop viewport. Exercise the real
save/reload journey. Inspect screenshots at their actual size and resolve
clipping, unexplained controls and inconsistent spacing before delivery.

These rules are also mandatory in the repository’s `AGENTS.md` so future changes
continue the same design language.
