# Demonstration script

Start with the fleet overview and confirm four connected simulated servers. Open `web-01` and inspect its CPU, memory, disk, network, and process views. Follow the new high-CPU incident after the simulator changes its observations. Explain that diagnosis cites evidence while leaving root-cause hypotheses and remediation decisions to the operator.

In the assistant, ask “What documentation is relevant to high CPU utilization?” Point out the references. In the service map, follow dependencies from the web frontend to the API. In ML Analytics, show measured model comparisons. In Settings → System, show queue counters. The recording uses SQLite and in-process workers. The standard full Compose deployment runs PostgreSQL and Redis with separate workers.
