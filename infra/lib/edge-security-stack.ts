import * as cdk from 'aws-cdk-lib';
import * as acm from 'aws-cdk-lib/aws-certificatemanager';
import * as iam from 'aws-cdk-lib/aws-iam';
import * as logs from 'aws-cdk-lib/aws-logs';
import * as route53 from 'aws-cdk-lib/aws-route53';
import * as wafv2 from 'aws-cdk-lib/aws-wafv2';
import { Construct } from 'constructs';

export interface EdgeSecurityStackProps extends cdk.StackProps {
  readonly domainName: string;
  readonly hostedZone: route53.IHostedZone;
  readonly wafSqliBlockMode: boolean;
}

/**
 * Deployed in us-east-1 (required by AWS for CloudFront ACM certs and CLOUDFRONT-scoped WAFv2).
 */
export class EdgeSecurityStack extends cdk.Stack {
  public readonly certificate: acm.Certificate;
  public readonly webAclArn: string;

  constructor(scope: Construct, id: string, props: EdgeSecurityStackProps) {
    super(scope, id, props);

    this.certificate = new acm.Certificate(this, 'CloudFrontCertificate', {
      domainName: props.domainName,
      subjectAlternativeNames: [`www.${props.domainName}`],
      validation: acm.CertificateValidation.fromDns(props.hostedZone),
    });

    const webAcl = new wafv2.CfnWebACL(this, 'CloudFrontWebAcl', {
      scope: 'CLOUDFRONT',
      defaultAction: { allow: {} },
      description: `WAFv2 Web ACL protecting ${props.domainName} against bots, scrapers, and SQLi`,
      visibilityConfig: {
        cloudWatchMetricsEnabled: true,
        metricName: 'HartaPoliticiiWebAcl',
        sampledRequestsEnabled: true,
      },
      rules: [
        {
          name: 'RateLimitDynamicPhp',
          priority: 10,
          action: { block: {} },
          statement: {
            rateBasedStatement: {
              limit: 200,
              aggregateKeyType: 'IP',
              // Exclude static assets so listing pages with many thumbnails do not throttle normal visitors.
              scopeDownStatement: {
                notStatement: {
                  statement: {
                    regexMatchStatement: {
                      regexString: '\\.(css|js|jpe?g|png|gif|ico|svg|woff2?)$',
                      fieldToMatch: { uriPath: {} },
                      textTransformations: [{ priority: 0, type: 'LOWERCASE' }],
                    },
                  },
                },
              },
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: 'RateLimitDynamicPhp',
            sampledRequestsEnabled: true,
          },
        },
        {
          name: 'RateLimitGlobal',
          priority: 20,
          action: { block: {} },
          statement: {
            rateBasedStatement: {
              limit: 1500,
              aggregateKeyType: 'IP',
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: 'RateLimitGlobal',
            sampledRequestsEnabled: true,
          },
        },
        {
          name: 'AWSManagedRulesAmazonIpReputationList',
          priority: 30,
          overrideAction: { none: {} },
          statement: {
            managedRuleGroupStatement: {
              vendorName: 'AWS',
              name: 'AWSManagedRulesAmazonIpReputationList',
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: 'AWSManagedRulesAmazonIpReputationList',
            sampledRequestsEnabled: true,
          },
        },
        {
          name: 'AWSManagedRulesKnownBadInputsRuleSet',
          priority: 40,
          overrideAction: { none: {} },
          statement: {
            managedRuleGroupStatement: {
              vendorName: 'AWS',
              name: 'AWSManagedRulesKnownBadInputsRuleSet',
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: 'AWSManagedRulesKnownBadInputsRuleSet',
            sampledRequestsEnabled: true,
          },
        },
        {
          name: 'AWSManagedRulesSQLiRuleSet',
          priority: 50,
          // Start in Count mode by default; flip wafSqliBlockMode=true after testing Romanian diacritics.
          overrideAction: props.wafSqliBlockMode ? { none: {} } : { count: {} },
          statement: {
            managedRuleGroupStatement: {
              vendorName: 'AWS',
              name: 'AWSManagedRulesSQLiRuleSet',
            },
          },
          visibilityConfig: {
            cloudWatchMetricsEnabled: true,
            metricName: 'AWSManagedRulesSQLiRuleSet',
            sampledRequestsEnabled: true,
          },
        },
      ],
    });

    // WAFv2 CloudWatch Logs group name MUST begin with "aws-waf-logs-".
    const wafLogGroup = new logs.LogGroup(this, 'WafLogGroup', {
      logGroupName: 'aws-waf-logs-hartapoliticii',
      retention: logs.RetentionDays.ONE_MONTH,
      removalPolicy: cdk.RemovalPolicy.DESTROY,
    });

    const wafLogGroupArnNoWildcard = cdk.Stack.of(this).formatArn({
      service: 'logs',
      resource: 'log-group',
      resourceName: wafLogGroup.logGroupName,
      arnFormat: cdk.ArnFormat.COLON_RESOURCE_NAME,
    });

    new logs.ResourcePolicy(this, 'WafLogDeliveryPolicy', {
      resourcePolicyName: 'HartaPoliticiiWafLogDelivery',
      policyStatements: [
        new iam.PolicyStatement({
          effect: iam.Effect.ALLOW,
          principals: [new iam.ServicePrincipal('delivery.logs.amazonaws.com')],
          actions: ['logs:CreateLogStream', 'logs:PutLogEvents'],
          resources: [`${wafLogGroupArnNoWildcard}:*`],
          conditions: {
            StringEquals: {
              'aws:SourceAccount': cdk.Aws.ACCOUNT_ID,
            },
            ArnLike: {
              'aws:SourceArn': cdk.Stack.of(this).formatArn({
                service: 'logs',
                resource: '*',
              }),
            },
          },
        }),
      ],
    });

    new wafv2.CfnLoggingConfiguration(this, 'WafLoggingConfiguration', {
      resourceArn: webAcl.attrArn,
      logDestinationConfigs: [wafLogGroupArnNoWildcard],
      // CloudFormation passes LoggingFilter through verbatim (PascalCase keys required).
      // Drop normal ALLOW traffic (already logged to S3 by CloudFront) to stay well within
      // CloudWatch Logs' 5 GB/mo Free Tier while keeping all BLOCK/COUNT security events.
      loggingFilter: {
        DefaultBehavior: 'DROP',
        Filters: [
          {
            Behavior: 'KEEP',
            Requirement: 'MEETS_ANY',
            Conditions: [
              { ActionCondition: { Action: 'BLOCK' } },
              { ActionCondition: { Action: 'COUNT' } },
              { ActionCondition: { Action: 'EXCLUDED_AS_COUNT' } },
            ],
          },
        ],
      },
    });

    this.webAclArn = webAcl.attrArn;

    new cdk.CfnOutput(this, 'CertificateArn', {
      value: this.certificate.certificateArn,
    });

    new cdk.CfnOutput(this, 'WebAclArn', {
      value: this.webAclArn,
    });
  }
}
