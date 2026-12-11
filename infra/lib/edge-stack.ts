import * as path from 'path';
import * as cdk from 'aws-cdk-lib';
import * as budgets from 'aws-cdk-lib/aws-budgets';
import * as acm from 'aws-cdk-lib/aws-certificatemanager';
import * as cloudfront from 'aws-cdk-lib/aws-cloudfront';
import * as origins from 'aws-cdk-lib/aws-cloudfront-origins';
import * as ecr from 'aws-cdk-lib/aws-ecr';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as route53 from 'aws-cdk-lib/aws-route53';
import * as targets from 'aws-cdk-lib/aws-route53-targets';
import * as s3 from 'aws-cdk-lib/aws-s3';
import * as secretsmanager from 'aws-cdk-lib/aws-secretsmanager';
import * as ssm from 'aws-cdk-lib/aws-ssm';
import { Construct } from 'constructs';

export interface EdgeStackProps extends cdk.StackProps {
  readonly domainName: string;
  readonly originDomainName: string;
  readonly hostedZone: route53.IHostedZone;
  readonly certificate: acm.ICertificate;
  readonly webAclArn: string;
  readonly logsBucket: s3.IBucket;
  readonly originSecret: secretsmanager.ISecret;
  readonly instanceRole: iam.IRole;
  readonly ingestApiRepository: ecr.IRepository;
  readonly crawlerRepository: ecr.IRepository;
  readonly blockedCountries: readonly string[];
  readonly monthlyBudgetUsd: number;
  readonly alertEmail?: string;
}

export class EdgeStack extends cdk.Stack {
  public readonly distributionId: string;

  constructor(scope: Construct, id: string, props: EdgeStackProps) {
    super(scope, id, props);

    const readOnlyGuardFn = new cloudfront.Function(this, 'ReadOnlyGuardFunction', {
      runtime: cloudfront.FunctionRuntime.JS_2_0,
      comment: 'Enforce bot/proxy blocks, GET/HEAD allowlist, normalize guard, www->apex 301, and query filtering',
      code: cloudfront.FunctionCode.fromFile({
        filePath: path.join(__dirname, 'cloudfront-fn', 'read-only-guard.js'),
      }),
    });

    // CloudFront OriginCustomHeader supports CloudFormation Secrets Manager dynamic references;
    // unsafeUnwrap() emits {{resolve:secretsmanager:...}} at synth time (never plaintext).
    const origin = new origins.HttpOrigin(props.originDomainName, {
      protocolPolicy: cloudfront.OriginProtocolPolicy.HTTPS_ONLY,
      httpsPort: 443,
      customHeaders: {
        'X-Origin-Secret': props.originSecret.secretValue.unsafeUnwrap(),
      },
    });

    // Unknown query strings are stripped in read-only-guard.js before cache lookup,
    // avoiding CloudFront's 10-param CachePolicy allowlist quota while preventing cache busting.
    const htmlCachePolicy = new cloudfront.CachePolicy(this, 'HtmlCachePolicy', {
      comment: 'HTML cache policy (query strings filtered by ReadOnlyGuardFunction)',
      defaultTtl: cdk.Duration.hours(6),
      minTtl: cdk.Duration.seconds(0),
      maxTtl: cdk.Duration.hours(24),
      enableAcceptEncodingBrotli: true,
      enableAcceptEncodingGzip: true,
      cookieBehavior: cloudfront.CacheCookieBehavior.none(),
      headerBehavior: cloudfront.CacheHeaderBehavior.none(),
      queryStringBehavior: cloudfront.CacheQueryStringBehavior.all(),
    });

    const apiCachePolicy = new cloudfront.CachePolicy(this, 'ApiCachePolicy', {
      comment: 'Read-only API cache policy (query strings filtered by ReadOnlyGuardFunction)',
      defaultTtl: cdk.Duration.minutes(5),
      minTtl: cdk.Duration.seconds(0),
      maxTtl: cdk.Duration.hours(1),
      enableAcceptEncodingBrotli: true,
      enableAcceptEncodingGzip: true,
      cookieBehavior: cloudfront.CacheCookieBehavior.none(),
      headerBehavior: cloudfront.CacheHeaderBehavior.none(),
      queryStringBehavior: cloudfront.CacheQueryStringBehavior.all(),
    });

    const staticCachePolicy = new cloudfront.CachePolicy(this, 'StaticCachePolicy', {
      comment: 'Static assets cache policy (allows ?v= cache-buster only)',
      defaultTtl: cdk.Duration.days(30),
      minTtl: cdk.Duration.days(1),
      maxTtl: cdk.Duration.days(90),
      enableAcceptEncodingBrotli: true,
      enableAcceptEncodingGzip: true,
      cookieBehavior: cloudfront.CacheCookieBehavior.none(),
      headerBehavior: cloudfront.CacheHeaderBehavior.none(),
      queryStringBehavior: cloudfront.CacheQueryStringBehavior.allowList('v'),
    });

    const functionAssociations: cloudfront.FunctionAssociation[] = [
      {
        function: readOnlyGuardFn,
        eventType: cloudfront.FunctionEventType.VIEWER_REQUEST,
      },
    ];

    const staticBehavior: cloudfront.BehaviorOptions = {
      origin,
      viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
      allowedMethods: cloudfront.AllowedMethods.ALLOW_GET_HEAD,
      cachedMethods: cloudfront.CachedMethods.CACHE_GET_HEAD,
      compress: true,
      cachePolicy: staticCachePolicy,
      responseHeadersPolicy: cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
      functionAssociations,
    };

    const distribution = new cloudfront.Distribution(this, 'Distribution', {
      comment: `Harta Politicii (${props.domainName}) read-only distribution`,
      domainNames: [props.domainName, `www.${props.domainName}`],
      certificate: props.certificate,
      webAclId: props.webAclArn,
      geoRestriction:
        props.blockedCountries.length > 0
          ? cloudfront.GeoRestriction.denylist(...props.blockedCountries)
          : undefined,
      priceClass: cloudfront.PriceClass.PRICE_CLASS_100,
      httpVersion: cloudfront.HttpVersion.HTTP2_AND_3,
      minimumProtocolVersion: cloudfront.SecurityPolicyProtocol.TLS_V1_2_2021,
      enableLogging: true,
      logBucket: props.logsBucket,
      logFilePrefix: 'cloudfront/',
      defaultBehavior: {
        origin,
        viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
        allowedMethods: cloudfront.AllowedMethods.ALLOW_GET_HEAD,
        cachedMethods: cloudfront.CachedMethods.CACHE_GET_HEAD,
        compress: true,
        cachePolicy: htmlCachePolicy,
        responseHeadersPolicy: cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
        functionAssociations,
      },
      additionalBehaviors: {
        '/api/*': {
          origin,
          viewerProtocolPolicy: cloudfront.ViewerProtocolPolicy.REDIRECT_TO_HTTPS,
          allowedMethods: cloudfront.AllowedMethods.ALLOW_GET_HEAD,
          cachedMethods: cloudfront.CachedMethods.CACHE_GET_HEAD,
          compress: true,
          cachePolicy: apiCachePolicy,
          responseHeadersPolicy: cloudfront.ResponseHeadersPolicy.SECURITY_HEADERS,
          functionAssociations,
        },
        '/images/*': staticBehavior,
        '/css/*': staticBehavior,
        '/js/*': staticBehavior,
        '/i/*': staticBehavior,
        '/banner/*': staticBehavior,
        '/wp-content/themes/pistruiatul/*': staticBehavior,
      },
      // Keep error TTLs short so transient origin/WAF errors are never cached for hours.
      errorResponses: [
        { httpStatus: 400, ttl: cdk.Duration.seconds(15) },
        { httpStatus: 403, ttl: cdk.Duration.seconds(15) },
        { httpStatus: 404, ttl: cdk.Duration.seconds(30) },
        { httpStatus: 500, ttl: cdk.Duration.seconds(10) },
        { httpStatus: 502, ttl: cdk.Duration.seconds(10) },
        { httpStatus: 503, ttl: cdk.Duration.seconds(10) },
        { httpStatus: 504, ttl: cdk.Duration.seconds(10) },
      ],
    });

    this.distributionId = distribution.distributionId;

    // Publish distribution ID to SSM Parameter Store so host post-crawler.sh discovers it cleanly.
    new ssm.StringParameter(this, 'DistributionIdParameter', {
      parameterName: '/hartapoliticii/cloudfront-distribution-id',
      stringValue: distribution.distributionId,
    });

    // Grant the EC2 instance role permission to invalidate ONLY this distribution.
    new iam.Policy(this, 'CloudFrontInvalidationPolicy', {
      roles: [props.instanceRole],
      statements: [
        new iam.PolicyStatement({
          sid: 'AllowInvalidateThisDistribution',
          effect: iam.Effect.ALLOW,
          actions: ['cloudfront:CreateInvalidation'],
          resources: [
            cdk.Stack.of(this).formatArn({
              service: 'cloudfront',
              region: '',
              resource: 'distribution',
              resourceName: distribution.distributionId,
            }),
          ],
        }),
      ],
    });

    // Grant the EC2 instance role pull access to the ingest-api and crawler ECR repositories.
    new iam.Policy(this, 'CrawlerEcrPullPolicy', {
      roles: [props.instanceRole],
      statements: [
        new iam.PolicyStatement({
          sid: 'AllowPullIngestApiAndCrawlerImages',
          effect: iam.Effect.ALLOW,
          actions: [
            'ecr:BatchCheckLayerAvailability',
            'ecr:GetDownloadUrlForLayer',
            'ecr:BatchGetImage',
          ],
          resources: [
            props.ingestApiRepository.repositoryArn,
            props.crawlerRepository.repositoryArn,
          ],
        }),
      ],
    });

    // Route 53 A and AAAA alias records for apex and www.
    const cfTarget = route53.RecordTarget.fromAlias(new targets.CloudFrontTarget(distribution));

    new route53.ARecord(this, 'ApexAliasA', {
      zone: props.hostedZone,
      target: cfTarget,
    });
    new route53.AaaaRecord(this, 'ApexAliasAAAA', {
      zone: props.hostedZone,
      target: cfTarget,
    });
    new route53.ARecord(this, 'WwwAliasA', {
      zone: props.hostedZone,
      recordName: 'www',
      target: cfTarget,
    });
    new route53.AaaaRecord(this, 'WwwAliasAAAA', {
      zone: props.hostedZone,
      recordName: 'www',
      target: cfTarget,
    });

    // Optional AWS Budget alert (configured via gitignored infra/config.local.json).
    if (props.alertEmail) {
      new budgets.CfnBudget(this, 'MonthlyCostBudget', {
        budget: {
          budgetName: 'hartapoliticii-monthly-budget',
          budgetType: 'COST',
          timeUnit: 'MONTHLY',
          budgetLimit: {
            amount: props.monthlyBudgetUsd,
            unit: 'USD',
          },
        },
        notificationsWithSubscribers: [
          {
            notification: {
              notificationType: 'ACTUAL',
              comparisonOperator: 'GREATER_THAN',
              threshold: 80,
              thresholdType: 'PERCENTAGE',
            },
            subscribers: [
              {
                subscriptionType: 'EMAIL',
                address: props.alertEmail,
              },
            ],
          },
          {
            notification: {
              notificationType: 'FORECASTED',
              comparisonOperator: 'GREATER_THAN',
              threshold: 100,
              thresholdType: 'PERCENTAGE',
            },
            subscribers: [
              {
                subscriptionType: 'EMAIL',
                address: props.alertEmail,
              },
            ],
          },
        ],
      });
    }

    new cdk.CfnOutput(this, 'DistributionId', {
      value: distribution.distributionId,
    });
    new cdk.CfnOutput(this, 'DistributionDomainName', {
      value: distribution.distributionDomainName,
    });
  }
}
