# Demonstration hosting options

Reviewed December 11, 2026. Check limits and account eligibility again before changing hosts.

| Option | Published terms and OpsMind fit |
| --- | --- |
| Cloudflare Pages | The free plan supports static asset deployments, with a 25 MiB limit per asset. This is the selected replay host. The replay uses HTTPS, a few small assets, and no WebSocket, serverless calls, database, or worker. A Cloudflare account with Pages project access is needed. [Pages limits](https://developers.cloudflare.com/pages/platform/limits/) · [Direct Upload](https://developers.cloudflare.com/pages/get-started/direct-upload/) |
| Vercel or Netlify | Vercel Hobby is for personal, non-commercial use. Netlify's free tier has a usage-credit budget. Either can serve this static replay. Keep the five-file artifact separate from any OpsMind backend deployment. [Vercel Hobby](https://vercel.com/docs/plans/hobby) · [Netlify plans](https://www.netlify.com/pricing/) |
| Render | Free web services spin down after inactivity and free PostgreSQL expires after 30 days. An always-on full-stack setup needs a budget for the API, workers, and storage. Render supports WebSockets on web services. [Free-instance limits](https://render.com/docs/free) · [Pricing](https://render.com/pricing) · [WebSockets](https://render.com/docs/websocket) |
| Railway or Fly.io | Railway's listed free service limits include 0.5 GB RAM and 0.5 GB volume storage per service. Fly.io meters Machines, volumes, and egress. Persistent workers and separate state services make full-stack capacity and monthly cost dependent on resource choices. [Railway pricing](https://railway.com/pricing) · [Fly.io resource pricing](https://fly.io/docs/about/pricing/) |
| Approved existing server | Run separate containers and volumes and publish only a hardened read-only gateway. Supports WSS and persistent workers, with the largest operational burden. Maintenance, patching, and budget depend on the owner's server. [OpsMind Compose topology](../../docker-compose.yml) |

For any managed full-stack trial, Neon or Supabase can provide PostgreSQL, and Qdrant Cloud can provide vectors. Before choosing managed Redis, verify the deployment against OpsMind's Lua scripts, sorted-set scheduling, leases, and Pub/Sub under the provider's command limits. Managed databases and queues still require a runtime for ML and AI workers. [Neon plans](https://neon.com/pricing) · [Supabase pricing](https://supabase.com/pricing) · [Upstash pricing](https://upstash.com/pricing) · [Qdrant Cloud pricing](https://qdrant.tech/pricing/)

**Recommendation:** publish only the static replay. It is the lowest-cost architecture considered and keeps the API and the eight tracked runtime/test dependency advisories out of the public request path. The separate full-stack recording demonstrates the real pipeline.
