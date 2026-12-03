# Harta Politicii — AWS CDK Infrastructure

AWS CDK v2 (TypeScript) infrastructure for Harta Politicii. For the complete architecture, threat model, cost profile, and deployment runbook, see [../docs/aws-deployment.md](../docs/aws-deployment.md).

## Public-Repo Secret Hygiene

- Never commit `config.local.json`, `cdk.context.json`, `cdk.out/`, `.env*`, or any credentials.
- Copy `config.example.json` to `config.local.json` (gitignored) and set your `alertEmail` and optional overrides.
- The AWS account ID is resolved from your active AWS CLI profile (`CDK_DEFAULT_ACCOUNT`) and is never hardcoded.

## Quick Commands

Install prerequisites from the repo root with `brew bundle` (`node`, `awscli`, `docker-buildx`, `session-manager-plugin`), then:

```sh
cd infra
npm install
npx tsc --noEmit

# Bootstrap both primary (eu-central-1) and CloudFront edge (us-east-1) regions once:
npx cdk bootstrap aws://$(aws sts get-caller-identity --query Account --output text)/eu-central-1
npx cdk bootstrap aws://$(aws sts get-caller-identity --query Account --output text)/us-east-1

# Step 1: Deploy DNS first and delegate nameservers at your registrar:
npx cdk deploy HartaPoliticiiDnsStack

# Step 2: Review diff and deploy remaining stacks (never use --hotswap or --express in prod):
npx cdk synth --strict
npx cdk diff
npx cdk deploy --all
```
