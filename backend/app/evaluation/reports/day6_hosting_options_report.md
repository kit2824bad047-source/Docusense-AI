# Day 6 hosting options

## Application requirements

DocuSense currently persists uploads, derived document artifacts, authentication/rate-limit SQLite data, and ChromaDB files. It also streams chat responses over SSE. This is a stateful, single-instance deployment until storage and rate limiting are moved to services designed for multi-instance operation.

## Recommendation

**Primary option: Render, one paid backend service with a persistent disk**, plus a frontend service or an external frontend host. Mount the disk at the configured data root and keep the backend to one instance. Render documents that disks attach to paid services, are available to only one instance, prevent multi-instance scaling, and disable zero-downtime deploys. This is operationally simple for a demonstrator but requires an outage during replacement and a separate backup strategy.

**Fallback: one Google Compute Engine VM with a persistent disk.** This matches the existing Docker Compose model and gives control over the OS, disk mount, reverse proxy, and backup schedule, at the cost of more patching, monitoring, TLS, and incident-response work.

No deployment was made and no provider or plan was selected. Obtain current written cost approval before provisioning.

## Alternatives considered

| Provider option | Relevant documented behavior | Assessment for this application |
|---|---|---|
| Render persistent disk | Preserves files under the mount across restarts/deploys; single service instance only; no zero-downtime deployment. | Suitable only as a single-instance, maintenance-window deployment. Paid plan and current cost need confirmation. |
| Google Compute Engine VM + Persistent Disk | Persistent block storage can be detached or moved and attached to a VM. | Good fit for current file-backed architecture; more operator responsibility. |
| Cloud Run + Cloud Storage FUSE volume | Cloud Run documents that FUSE is not fully POSIX and does not provide concurrency control/file locking for concurrent writes. Request timeouts are configurable up to 60 minutes. | Not recommended for SQLite/Chroma files on a mounted bucket. A 660-second SSE proxy timeout also needs end-to-end testing against the chosen platform. |
| ECS + EFS | ECS supports EFS mounts for tasks, including Fargate on supported platform versions. | Viable platform candidate, but Chroma/SQLite behavior, lock semantics, and SSE path require a staging proof before selection. |
| Azure Container Apps + Azure Files | Azure Files is documented as permanent storage. | Candidate only after filesystem locking and Chroma/SQLite compatibility tests; these were not established here. |

## References

- [Render persistent disks](https://render.com/docs/disks)
- [Google Compute Engine Persistent Disk](https://cloud.google.com/compute/docs/disks/persistent-disks)
- [Cloud Run Cloud Storage volume limitations](https://cloud.google.com/run/docs/configuring/services/cloud-storage-volume-mounts)
- [Cloud Run request timeouts](https://cloud.google.com/run/docs/configuring/request-timeout)
- [Amazon ECS EFS volumes](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/efs-volumes.html)
- [Azure Container Apps storage mounts](https://learn.microsoft.com/en-us/azure/container-apps/storage-mounts)

Pricing was not checked or estimated. Provider docs are architectural references, not a selection or approval.
