# Dev Env Troubleshooting

## Env Creation Errors

### `The image with imageId {imageDigest:'null', imageTag:'<tag>'} does not exist within the repository with name '<repository>' in the registry with id '<id>'`

The image hasn't been built yet.
- Did you add `[build]` to your commit message to trigger a build?
- Did the Argo Workflows build succeed?

### `The repository with name '<repository>' does not exist in the registry with id '<id>'`

The `repository` value in your containers spec doesn't match any repo in the image registry. Check that the repository name is correct.

### `Value error, duplicate container name`

You have two `containers` or `initContainers` entries with the same `name`. Each container name within a service must be unique.

### `400, message='Bad Request', url='http://argocd-server.argocd/...'`

Comes from Argo CD. Most commonly caused by an env with the same `name` already existing. Delete the existing env first or choose a different name.

### `JSON decode error`

The request body is not valid JSON. Validate with a linter before sending.

### `Extra inputs are not permitted`

A field in your request body is not part of the schema. Check the full schema in the main SKILL.md.

## Adding a New Service

To add support for a new service in Dev Env, open an OPS ticket. DevOps will populate:
- `gitops/dev-env/template/helm/Chart.yaml`
- `gitops/dev-env/template/helm/values.yaml`

(Requires onechart version `>= 0.4.0`.)
