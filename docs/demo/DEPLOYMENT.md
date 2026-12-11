# Deploy the read-only replay

[Public replay](https://opsmind-v4-demo.pages.dev/) · [Deployment artifact](../../infrastructure/demo/) · [Security review](SECURITY.md) · [Hosting decision](DEPLOYMENT_OPTIONS.md)

To preview locally, run `python3 -m http.server 8090 --bind 127.0.0.1 --directory infrastructure/demo` from the repository root and open [the loopback preview](http://127.0.0.1:8090). No sign-in is needed.

On an authorized Cloudflare Pages account, use a **Direct Upload** project and upload only the files listed in the [artifact guide](../../infrastructure/demo/README.md). No environment variables, API secrets, build command, or backend origin are required. Confirm HTTPS, request only the public asset paths, verify response headers, and run the desktop/mobile browser checks in a new session before adding the URL to the README.

For a private full-stack demonstration, use an isolated deployment from the [standard Compose stack](../../docker-compose.yml) with distinct service credentials and volumes. Keep all database ports and the direct ingestion endpoint off the public network. A public full-stack gateway still requires an explicit route allowlist, bounded sessions and resource usage, and a separate security review.
