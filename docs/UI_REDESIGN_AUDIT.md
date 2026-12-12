# Frontend audit

The existing [V4 screenshots](screenshots/v4/) provide the historical desktop baseline. The source separates the authenticated shell, shared primitives, query hooks and routes. Shared changes reach the application without duplicating its API logic.

| Surface | Baseline issue | Implementation and validation |
| --- | --- | --- |
| Shell and authentication | Flat navigation, mobile drawer without a focus trap, small page headings | Group destinations, reuse an accessible dialog, and preserve both logo assets. Check keyboard and browser journeys. |
| Overview, servers, metrics, processes and logs | Similar panel weights, dense table headers, chart fills with repeated identifiers | Clarify hierarchy and table grouping. Check live updates and mobile layout. |
| Incidents, assistant and knowledge | Evidence and actions can compete with surrounding data | Preserve advisory and source distinctions. Dedicated evidence workflow refinements need separate review. |
| Service Map and ML Analytics | Dense technical views depend on desktop space | Retain graph and evaluation behavior. Check overflow and visible labels. |
| Alert Rules and Settings | Sensitive controls depend on existing permissions | Preserve role boundaries. Run workflow and queue checks. |
