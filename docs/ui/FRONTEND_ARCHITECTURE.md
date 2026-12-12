# Frontend architecture

Next.js App Router owns public and authenticated layouts. TanStack Query and the existing API client own server data. Zustand owns session and UI state, and the live connection hook continues to feed telemetry updates. Presentation changes are shared through layout components, theme tokens and primitives. The redesign preserves existing route contracts and the advisory distinction between evidence and hypotheses.
