# V3 dependency security

The production npm audit initially reported one moderate and one high finding. Next.js 15.5.29 pulled in PostCSS 8.4.31, while the project also used PostCSS 8.5.6 for its frontend build. The audit reported the PostCSS advisory directly and through Next.js. Its automatic remediation proposed a Next.js major upgrade.

V3 pins PostCSS 8.5.34 and uses npm's dependency override to resolve Next.js to the same version. A clean npm install from the updated lockfile succeeded and the production audit returned zero reported advisories. Next.js still uses PostCSS during CSS compilation. Reachability through runtime routes and untrusted CSS inputs was not established. [Audit counts](../reports/v3_final/frontend_dependency_audit.json)

The isolated Python audit of `requirements.txt` reported 102 advisory entries across six packages. Runtime paths to review first include JWT authentication, upload parsing, application routing, JSON serialization, and PDF ingestion. Pytest is a test dependency. The scanner's entries require applicability review. Some fixes require major-version compatibility work, and four entries lack a fixed version in the audit response. Treat uploads as a restricted surface while the Python remediation is open. Container package scanning remains pending. [Python audit inventory](../reports/v3_final/python_dependency_audit.json)
