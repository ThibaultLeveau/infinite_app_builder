# Design system

A focused workspace for thoughtful development. DevLoop borrows the quiet
structure of Codex: persistent navigation, a clear work area, and controls that
stay out of the conversation.

## Principles

**Lead with the work.** Projects and conversations occupy the main surface.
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
- Chats: a bounded message column and a visible composer. Show saved messages
  honestly, with an explicit execution limitation beside the composer.
- Navigation: outline SVG icons from the shared macro, a neutral selected state,
  consistent labels and real links. No decorative arrows on controls. Keep the
  sidebar's project list separate from recent conversations and global tools.
  Every project shares Overview, Conversations, Development, Changelog, Decisions
  and Settings links. On narrow screens all six remain visible in a grid.
  Underline the active project destination; reserve dark buttons for primary
  actions. General, Loop settings and Fixture runs belong to project Settings.
  Workspace settings explicitly names the separate global integration area.
- Small screens: a collapsible workspace sidebar, one-column forms and cards,
  wrapping toolbars, and no page-level horizontal overflow at 320px.
- Workflow graphs: bounded SVG canvas, semantic step buttons, an accessible list,
  inspectable evidence and preserved iteration history. Blue/green/red identify
  running/passed/failed states with text as well as color. Animate only actual
  activity; stop animation when disconnected or reduced motion is requested.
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

Check the empty workspace, a populated project, a long conversation title,
integration forms, invalid form input and a documentation page. Test keyboard
navigation and widths of 320px, 768px and a desktop viewport. Exercise the real
save/reload journey. Inspect screenshots at their actual size and resolve
clipping, unexplained controls and inconsistent spacing before delivery.

These rules are also mandatory in the repository’s `AGENTS.md` so future changes
continue the same design language.
