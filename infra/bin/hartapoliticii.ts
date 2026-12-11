#!/usr/bin/env node
import * as cdk from 'aws-cdk-lib';
import { loadConfig } from '../lib/config';
import { DnsStack } from '../lib/dns-stack';
import { EdgeSecurityStack } from '../lib/edge-security-stack';
import { StorageStack } from '../lib/storage-stack';
import { ComputeStack } from '../lib/compute-stack';
import { EdgeStack } from '../lib/edge-stack';

const app = new cdk.App();
const config = loadConfig(app);

// Never hardcode AWS account IDs in this public repo; resolved from local AWS CLI profile.
const account = process.env.CDK_DEFAULT_ACCOUNT;
const primaryEnv: cdk.Environment = { account, region: config.primaryRegion };
const usEast1Env: cdk.Environment = { account, region: 'us-east-1' };

const dnsStack = new DnsStack(app, 'HartaPoliticiiDnsStack', {
  env: primaryEnv,
  terminationProtection: true,
  crossRegionReferences: true,
  domainName: config.domainName,
});

const edgeSecurityStack = new EdgeSecurityStack(app, 'HartaPoliticiiEdgeSecurityStack', {
  env: usEast1Env,
  crossRegionReferences: true,
  domainName: config.domainName,
  hostedZone: dnsStack.hostedZone,
  wafSqliBlockMode: config.wafSqliBlockMode,
});

const storageStack = new StorageStack(app, 'HartaPoliticiiStorageStack', {
  env: primaryEnv,
  terminationProtection: true,
});

const computeStack = new ComputeStack(app, 'HartaPoliticiiComputeStack', {
  env: primaryEnv,
  crossRegionReferences: true,
  domainName: config.domainName,
  cloudfrontPrefixListId: config.cloudfrontPrefixListId,
  hostedZone: dnsStack.hostedZone,
  backupsBucket: storageStack.backupsBucket,
  mediaBucket: storageStack.mediaBucket,
  webRepository: storageStack.webRepository,
  originSecret: storageStack.originSecret,
  dbRootSecret: storageStack.dbRootSecret,
  dbWebSecret: storageStack.dbWebSecret,
  dbCrawlerSecret: storageStack.dbCrawlerSecret,
});

new EdgeStack(app, 'HartaPoliticiiEdgeStack', {
  env: primaryEnv,
  crossRegionReferences: true,
  domainName: config.domainName,
  originDomainName: computeStack.originDomainName,
  hostedZone: dnsStack.hostedZone,
  certificate: edgeSecurityStack.certificate,
  webAclArn: edgeSecurityStack.webAclArn,
  logsBucket: storageStack.logsBucket,
  originSecret: storageStack.originSecret,
  instanceRole: computeStack.instanceRole,
  ingestApiRepository: storageStack.ingestApiRepository,
  crawlerRepository: storageStack.crawlerRepository,
  blockedCountries: config.blockedCountries,
  monthlyBudgetUsd: config.monthlyBudgetUsd,
  alertEmail: config.alertEmail,
});

cdk.Tags.of(app).add('Project', 'hartapoliticii');
cdk.Tags.of(app).add('ManagedBy', 'aws-cdk');
