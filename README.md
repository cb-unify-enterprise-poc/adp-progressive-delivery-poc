# ADP Progressive Delivery POC

This repository is a simulation-first reference for orchestrating rolling,
blue/green, and canary deployments from a CloudBees Unify staged release.

The initial version intentionally does **not** connect to Kubernetes or
OpenShift. It validates the release manifest, exercises the staged workflow,
pauses blue/green and canary deployments for a Promote or Abort decision, and
publishes deployment evidence. This lets the ADP team validate the Unify
experience safely while the production `progressive.py` implementation is
being obtained.

## Repository structure

```text
.cloudbees/
├── scripts/
│   └── progressive.py
└── workflows/
    ├── progressive-deploy.yaml
    └── progressive-release.yaml
charts/
└── progressive-app/
    ├── Chart.yaml
    ├── values.yaml
    └── templates/
        ├── rollout.yaml
        └── services.yaml
examples/
└── sample-manifest.json
```

## What the simulation demonstrates

- One release input selects `rolling`, `bluegreen`, or `canary`.
- Rolling completes automatically.
- Blue/green and canary pause for a Promote or Abort decision.
- Evidence is published before and after the decision.
- A forced health failure exercises the failure and rollback evidence path.
- No cluster credentials are required.
- No Kubernetes resources are created or changed.
- No artifact is registered as deployed while the workflow is in simulation
  mode.

## Create the repository

Create a repository in the connected GitHub organization, for example:

```text
cb-unify-enterprise-poc/adp-progressive-delivery-poc
```

Push this directory to the repository and create a component for it in the ADP
tenant.

## Create the staged release workflow

Use `.cloudbees/workflows/progressive-release.yaml` as the application staged
workflow. CloudBees supplies the `manifest` input when the workflow is launched
as an application release.

For an initial manual test, use the contents of
`examples/sample-manifest.json`, replacing the placeholder artifact ID with a
real artifact version ID if the UI validates artifact references.

Recommended inputs:

| Input | Example |
|---|---|
| `environment` | `adp-fit` |
| `namespace` | `cloudbees-rollouts-poc` |
| `strategy` | `bluegreen` |
| `fail-health` | `false` |

## Test sequence

1. Run `rolling` with `fail-health=false`. It should finish without approval.
2. Run `bluegreen`. Select **Promote** at the approval.
3. Run `bluegreen` again. Select **Abort**, not Reject.
4. Run `canary` and test both decisions.
5. Run any strategy with `fail-health=true` to test rollback evidence.

The standard approval UI still exposes Reject. Rejecting the approval may skip
the downstream decision job. Use the explicit Abort choice so rollback and
final evidence are executed.

## Moving to a real cluster

Do not enable real mode with the placeholder script. When the tested
implementation is available:

1. Replace `.cloudbees/scripts/progressive.py`.
2. Add the ADP Edge Runner labels to both execution jobs.
3. Configure the Kubernetes or OpenShift server, CA, and service-account
   credentials at the environment scope.
4. Replace the public tooling image with an ADP Artifactory-hosted image that
   contains Python, Helm, kubectl or oc, and the Argo Rollouts CLI.
5. Confirm the Argo Rollouts controller and CRDs are installed.
6. Apply namespace-scoped RBAC.
7. Replace the demo chart with an ADP chart or parameterize the chart path.
8. Add smoke tests or an Argo AnalysisTemplate.
9. Enable deployed-artifact registration only after successful promotion.
10. Test approval timeout and Reject behavior before production use.

The placeholder script exits immediately if `MODE=real` to prevent accidental
cluster changes.
