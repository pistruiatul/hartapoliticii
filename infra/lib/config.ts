import * as fs from 'fs';
import * as path from 'path';
import * as cdk from 'aws-cdk-lib';

export interface AppConfig {
  readonly domainName: string;
  readonly primaryRegion: string;
  readonly cloudfrontPrefixListId: string;
  readonly monthlyBudgetUsd: number;
  readonly wafSqliBlockMode: boolean;
  readonly blockedCountries: readonly string[];
  readonly alertEmail?: string;
}

interface LocalConfigFile {
  readonly domainName?: string;
  readonly primaryRegion?: string;
  readonly cloudfrontPrefixListId?: string;
  readonly monthlyBudgetUsd?: number;
  readonly wafSqliBlockMode?: boolean;
  readonly blockedCountries?: readonly string[];
  readonly alertEmail?: string;
}

const DEFAULTS: AppConfig = {
  domainName: 'hartapoliticii.ro',
  primaryRegion: 'eu-central-1',
  // AWS-managed com.amazonaws.global.cloudfront.origin-facing prefix list in eu-central-1.
  cloudfrontPrefixListId: 'pl-a3a144ca',
  monthlyBudgetUsd: 40,
  // Block SQLi probes at the edge (verified against live WAF logs; override to false in config.local.json if debugging).
  wafSqliBlockMode: true,
  // CloudFront native geographic denylist (evaluated before WAF at $0/mo; override in config.local.json if needed).
  blockedCountries: ['CN'],
};

function readLocalConfig(): LocalConfigFile {
  const localPath = path.join(__dirname, '..', 'config.local.json');
  if (!fs.existsSync(localPath)) {
    return {};
  }
  const raw = fs.readFileSync(localPath, 'utf-8');
  return JSON.parse(raw) as LocalConfigFile;
}

function readContextString(app: cdk.App, key: string): string | undefined {
  const val = app.node.tryGetContext(key) as unknown;
  return typeof val === 'string' && val.trim().length > 0 ? val.trim() : undefined;
}

function readContextBoolean(app: cdk.App, key: string): boolean | undefined {
  const val = app.node.tryGetContext(key) as unknown;
  if (typeof val === 'boolean') {
    return val;
  }
  if (typeof val === 'string') {
    if (val.toLowerCase() === 'true') return true;
    if (val.toLowerCase() === 'false') return false;
  }
  return undefined;
}

function readContextNumber(app: cdk.App, key: string): number | undefined {
  const val = app.node.tryGetContext(key) as unknown;
  if (typeof val === 'number' && !Number.isNaN(val)) {
    return val;
  }
  if (typeof val === 'string') {
    const parsed = Number(val);
    if (!Number.isNaN(parsed)) return parsed;
  }
  return undefined;
}

export function loadConfig(app: cdk.App): AppConfig {
  const local = readLocalConfig();
  const rawEmail = readContextString(app, 'alertEmail') ?? local.alertEmail;
  const alertEmail =
    rawEmail && rawEmail !== 'replace-with-your-email@example.com'
      ? rawEmail
      : undefined;

  return {
    domainName: readContextString(app, 'domainName') ?? local.domainName ?? DEFAULTS.domainName,
    primaryRegion:
      readContextString(app, 'primaryRegion') ?? local.primaryRegion ?? DEFAULTS.primaryRegion,
    cloudfrontPrefixListId:
      readContextString(app, 'cloudfrontPrefixListId') ??
      local.cloudfrontPrefixListId ??
      DEFAULTS.cloudfrontPrefixListId,
    monthlyBudgetUsd:
      readContextNumber(app, 'monthlyBudgetUsd') ??
      local.monthlyBudgetUsd ??
      DEFAULTS.monthlyBudgetUsd,
    wafSqliBlockMode:
      readContextBoolean(app, 'wafSqliBlockMode') ??
      local.wafSqliBlockMode ??
      DEFAULTS.wafSqliBlockMode,
    blockedCountries: local.blockedCountries ?? DEFAULTS.blockedCountries,
    alertEmail,
  };
}
